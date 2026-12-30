"""Cross-check both sides of the critical sample with independent box least squares.

Once the two measurements differ, the remaining controls are independent.
The minimax value is the larger of the two individual optimal tracking errors.
"""
import csv
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.linalg import toeplitz
from scipy.optimize import lsq_linear
from scipy.signal import cont2discrete, dlsim

ROOT=Path(__file__).resolve().parents[1]/'outputs/preview-repair-05'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def solve(path, digest, k):
    assert hashlib.sha256(path.read_bytes()).hexdigest()==digest
    with path.open(encoding='utf-8') as f:
        data=list(csv.DictReader(f))
    u,d=np.array([[float(r[key] or 0.) for r in data[:600]] for key in ('applied_input','disturbance')])
    cfg=read(path.with_name('config.json'))
    assert cfg['conditions']['dt_s']==.02 and cfg['conditions']['input_limit']==5.
    m=cfg['plant']['mass_kg']
    system=cont2discrete((np.array([[0.,1.],[-4./m,-.6/m]]),np.array([[0.],[1./m]]),
                          np.array([[1.,0.]]),np.zeros((1,1))),.02)
    u[k:]=0.
    error=dlsim(system,u+d)[1].ravel()-.5
    impulse=dlsim(system,np.r_[1.,np.zeros(599-k)])[1].ravel()[1:]
    matrix=toeplitz(impulse,np.r_[impulse[0],np.zeros(len(impulse)-1)])
    fit=lsq_linear(matrix,-error[k+1:],bounds=(-5.,5.),method='bvls',tol=1e-10,max_iter=1200)
    assert fit.success and fit.optimality<1e-9 and max(abs(fit.x))<=5.+1e-12
    u[k:-1]=fit.x
    nrmse=2*np.linalg.norm(dlsim(system,u+d)[1].ravel()[25:]-.5)/np.sqrt(575.)
    return dict(nrmse=float(nrmse),optimality=float(fit.optimality),iterations=int(fit.nit))


def main():
    if not __debug__:
        raise RuntimeError('Run with integrity checks enabled')
    source=ROOT/'shared-prefix.json'
    results=[]
    for pair in read(source)['pairs']:
        if pair['first_infeasible'] is None:
            continue
        cid=pair['candidate_id']
        for point in pair['samples']:
            if point['time_s'] not in (pair['last_relaxed_feasible'],pair['first_infeasible']):
                continue
            assert point['time_s']>=pair['first_distinguishable_s']
            values=[solve(ROOT/f'fresh/preview-c{cid}-{idx:03d}/trace.csv',h,point['k'])
                    for idx,h in zip(pair['cases'],pair['trace_sha256'])]
            worst=max(r['nrmse'] for r in values)
            assert point['lower']<=worst<=point['upper']
            results.append(dict(candidate_id=cid,cases=pair['cases'],time_s=point['time_s'],
                                values=values,worst=worst,within_bounds=True))
    assert len(results)==4
    out=dict(source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
             method='Bounded least squares after the first distinguishable sample',points=results)
    target=ROOT/'shared-prefix-check.json'
    if target.exists():
        assert read(target)==out
    else:
        target.write_text(json.dumps(out,indent=2,allow_nan=False),encoding='utf-8')
    print(len(results),'paired optima within bounds')


if __name__=='__main__':
    main()
