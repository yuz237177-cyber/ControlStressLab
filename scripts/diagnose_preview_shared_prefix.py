"""Optimistic offline bound on a short/long pair under the original force cap.

Keep actual forces before k, require the same forces until the two widths
can give distinct measurements, and allow an oracle to choose every other force.
A supporting hyperplane of a mixture of the two squared errors certifies the
lower bound independently of solver optimality. Upper bounds use explicit,
clipped, feasible controls for this relaxed problem only.
"""
import csv
import math
from pathlib import Path

import clarabel
import numpy as np
from scipy import sparse
from scipy.signal import cont2discrete, dlsim

from diagnose_preview_onset_reserve import ROOT, read, sha


def load_run(row):
    path = ROOT/row['trace_file']
    assert sha(path)==row['trace_sha256']
    cfg = read(path.with_name('config.json'))
    with path.open(encoding='utf-8',newline='') as f:
        raw=list(csv.DictReader(f))
    assert len(raw)==601 and all(float(r['reference'])==.5 for r in raw[25:])
    assert cfg['conditions']['dt_s']==.02 and cfg['conditions']['input_limit']==5.
    y,u,d,measurement = (np.array([float(r[name] or 0.) for r in raw])
                         for name in ('output','applied_input','disturbance','measurement'))
    m = cfg['plant']['mass_kg']
    system = cont2discrete((np.array([[0.,1.],[-4./m,-.6/m]]),np.array([[0.],[1./m]]),
                           np.eye(2),np.zeros((2,1))),.02)
    assert max(abs(dlsim(system,u+d)[1][:,0]-y))<1e-10
    assert abs(np.linalg.norm(y[25:600]-.5)/math.sqrt(575)/.5-row['nrmse'])<1e-11
    return dict(config=cfg, y=y, u=u, d=d, measurement=measurement, system=system)


def relaxed_bounds(pair,k,split):
    # Only inputs k..598 can affect the scored outputs y[k+1]..y[599].
    n = 599-k
    common = max(0,split-k)
    size = 2*n-common
    ad,bd = pair[0]['system'][:2]
    g = np.zeros((n,n))
    state=bd[:,0].copy()
    for i in range(n):
        j=np.arange(n-i)
        g[j+i,j]=state[0]
        state=ad@state
    models=[]
    constraints=[sparse.eye(size),-sparse.eye(size)]
    rhs=[np.full(2*size,5.)]
    for i,run in enumerate(pair):
        cols=np.r_[np.arange(common),np.arange(common,n)+i*(n-common)]
        y,u=run['y'],run['u']
        fixed=float(np.linalg.norm(y[25:k+1]-.5))
        base=y[k+1:600]-.5-g@u[k:599]
        # The two epigraph norm constraints share one scalar radius.
        mat=np.zeros((n+2,size+1))
        mat[0,-1]=-1.
        mat[2:,cols]=-g
        models.append((fixed,base,cols))
        constraints.append(sparse.csc_matrix(mat))
        rhs.append(np.r_[0.,fixed,base])
    box=sparse.hstack((sparse.vstack(constraints[:2]),sparse.csc_matrix((2*size,1))))
    a=sparse.vstack([box]+constraints[2:],format='csc')
    cones=[clarabel.NonnegativeConeT(2*size),clarabel.SecondOrderConeT(n+2),clarabel.SecondOrderConeT(n+2)]
    settings=clarabel.DefaultSettings()
    settings.verbose=False
    settings.tol_gap_abs=settings.tol_gap_rel=settings.tol_feas=1e-10
    solver=clarabel.DefaultSolver(sparse.csc_matrix((size+1,size+1)),np.r_[np.zeros(size),1.],
                                  a,np.concatenate(rhs),cones,settings)
    sol=solver.solve()
    x=np.clip(np.asarray(sol.x[:size]),-5.,5.)
    weights=np.maximum([sol.z[2*size],sol.z[2*size+n+2]],0.)
    weights/=sum(weights)
    assert np.all(np.isfinite(x)) and np.all(np.isfinite(weights))
    # For any feasible z, max_i E_i(z) >= sum w_i E_i(z) >=
    # sum w_i E_i(x) + grad(x)'(z-x). Minimize the affine part over the box.
    gradient=np.zeros(size)
    values=[]
    commands=[]
    for run,(fixed,base,cols),weight in zip(pair,models,weights):
        residual=base+g@x[cols]
        gradient[cols]+=2*weight*(g.T@residual)
        values.append(fixed**2+float(residual@residual))
        command=run['u'].copy()
        command[k:599]=x[cols]
        commands.append(command)
        simulated=dlsim(run['system'],command+run['d'])[1][:,0]
        assert max(abs(simulated[k+1:600]-.5-residual))<1e-9
        assert abs(float(np.sum((simulated[25:600]-.5)**2))-values[-1])<1e-9
    assert np.max(abs(commands[0][:split]-commands[1][:split]))<1e-9
    lower=float(weights@values - 5.*np.sum(abs(gradient)) - gradient@x)
    upper=max(values)
    assert lower<=upper+1e-10
    # Numerical padding in squared metre samples. This is not interval arithmetic.
    scale=lambda cost:math.sqrt(max(0.,cost)/575.)/.5
    return dict(k=k,time_s=round(k*.02,2),lower=scale(lower-1e-8),upper=scale(upper+1e-8),
                weight_short=float(weights[0]),solver=str(sol.status))


def diagnose(rows):
    pair=list(map(load_run,rows))
    a,b=pair
    c1,c2=a['config'],b['config']
    assert all(c1[key]==c2[key] for key in ('plant','conditions','reference'))
    ds,dl=c1['disturbance'],c2['disturbance']
    assert ds['start_s']==dl['start_s'] and ds['amplitude']==dl['amplitude']
    assert ds['pulse_width_s']==.6 and dl['pulse_width_s']==2.4
    start=round(ds['start_s']/.02)
    end=start+30
    split=end+1+round(c1['conditions']['measurement_delay_s']/.02)
    assert np.array_equal(a['measurement'][:split],b['measurement'][:split])
    assert np.array_equal(a['u'][:split],b['u'][:split])
    samples={}
    def check(k):
        if k not in samples:
            samples[k]=relaxed_bounds(pair,k,split)
        return samples[k]
    for k in (start,start+6,start+9,start+10,end,split,split+1):
        check(k)
    # The feasible set shrinks as a longer executed prefix is fixed.
    lo=start
    hi=split+1
    if check(lo)['upper']<=.05 and check(hi)['lower']>.05:
        while hi-lo>1:
            mid=(lo+hi)//2
            result=check(mid)
            if result['lower']>.05:
                hi=mid
            elif result['upper']<=.05:
                lo=mid
            else:
                break
    return dict(candidate_id=rows[0]['candidate_id'],cases=[r['case_index'] for r in rows],
                trace_sha256=[r['trace_sha256'] for r in rows],first_distinguishable_s=round(split*.02,2),
                last_relaxed_feasible=max((v['time_s'] for v in samples.values() if v['upper']<=.05),default=None),
                first_infeasible=min((v['time_s'] for v in samples.values() if v['lower']>.05),default=None),
                samples=[samples[k] for k in sorted(samples)])


def main():
    import json
    if not __debug__:
        raise RuntimeError('Run with integrity checks enabled')
    audit=ROOT/'fresh/independent-raw-audit.json'
    receipt=read(ROOT/'frozen/validation-receipt.json')
    assert receipt['audit_sha256']['fresh']==sha(audit)
    assert read(audit)['files_sha256']['fresh/results.json']==sha(ROOT/'fresh/results.json')
    rows=read(ROOT/'fresh/results.json')
    index={(r['candidate_id'],r['case_index']):r for r in rows}
    short_ids=sorted({r['case_index']-r['case_index']%2 for r in rows
                      if r['case_index']>=268 and not r['passed']})
    pairs=[diagnose([index[cid,i],index[cid,i+1]]) for i in short_ids for cid in sorted({k[0] for k in index})]
    output=dict(scope='Post hoc paired lower and upper bounds for the relaxed minimax problem. The oracle knows '
                'the actual mass, sign and start time. Only +/-5 N, executed prefix and common-action constraints '
                'are retained. Upper bounds are not achievable-control claims. Numerical checks, not formal proofs.',
                script_sha256=sha(Path(__file__)),fresh_audit_sha256=sha(audit),pairs=pairs)
    target=ROOT/'shared-prefix.json'
    if target.exists():
        assert read(target)==output
    else:
        target.write_text(json.dumps(output,indent=2,allow_nan=False),encoding='utf-8')
    for p in pairs:
        print(p['candidate_id'],p['cases'],p['last_relaxed_feasible'],p['first_infeasible'])


if __name__=='__main__':
    main()
