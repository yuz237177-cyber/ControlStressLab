"""Post-hoc numerical diagnostic only. Keep the original audit and gates unchanged.

The old gap bound uses a tangent for the smooth QP and keeps the kink exact.
A stronger lower model also retains w*(delta u0)^2: the first row of the
difference matrix is e0, and all other quadratic terms are positive
semidefinite. Hence for fixed u0 the old tail bound remains valid. Minimize
the resulting piecewise quadratic at the box ends, kink or stationary points.
This estimates objective loss, not KKT residual or position error.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path

from audit_preview_release import reserve, horizon, read, rows, sha, np, GAPS
from scipy.linalg import solve_triangular, cholesky
from scipy.optimize import lsq_linear


def bounds(log,k,ctl):
    row = log[k]
    f,g = reserve.forecast(float(row['estimated_mass']))
    x = np.array([float(row[key]) for key in ('estimated_output','estimated_velocity','estimated_disturbance')])
    u0,prev = float(row['requested_input']),float(log[k-1]['requested_input'])
    w,penalty = float(row['effective_move_weight']),float(row['first_move_l1_used'])
    diff = np.eye(80)-np.eye(80,k=-1)
    target = .504+horizon(row,ctl)
    h = g.T@g + w*(diff.T@diff) + ctl['input_weight']*np.eye(80)
    linear = g.T@(f@x-target) - ctl['input_weight']*(4*target-x[2])
    linear[0] -= w*prev
    l = cholesky(h[1:,1:],lower=True)
    rhs = solve_triangular(l,-linear[1:]-h[1:,0]*u0,lower=True)
    sol = lsq_linear(l.T,rhs,bounds=(-5.,5.),method='bvls',tol=1e-12,max_iter=200)
    assert sol.success
    u = np.r_[u0,np.clip(sol.x,-5.,5.)]
    grad = 2*(h@u+linear)
    tail = np.sum(np.maximum(grad[1:]*(u[1:]+5),grad[1:]*(u[1:]-5)))
    def gain(v):
        return grad[0]*(u0-v) + penalty*(abs(u0-prev)-abs(v-prev))
    points = [-5.,5.,prev,u0]
    loose = tail+max(map(gain,points))
    points.extend([np.clip(u0-(grad[0]+s*penalty)/(2*w),-5.,5.) for s in (-1,1)])
    tight = tail+max(gain(v)-w*(u0-v)**2 for v in points)
    assert 0.<=tight<=loose+1e-15
    return float(loose),float(tight)


def one(task):
    folder,r,manifest = task
    path = (folder.parent/r['trace_file']).with_name('observer.csv')
    assert sha(path)==manifest
    log = rows(path)
    times = set(GAPS)
    for k,v in enumerate(log):
        if v.get('early_prompt')=='True' or (v.get('withdrawn')=='True' and log[k-1]['withdrawn']=='False'):
            times.add(k)
    return [dict(trace=r['trace_file'],sample=k,linear_bound=a,quadratic_bound=b,
                 recorded_KKT=float(log[k]['first_move_KKT_residual']))
            for k in sorted(times) for a,b in [bounds(log,k,r['controller'])]]


def check(folder,pool):
    path = folder/'independent-raw-audit.json'
    audit = read(path)
    manifest = audit['files_sha256']
    assert audit['passed'] and sha(folder/'results.json')==manifest[folder.name+'/results.json']
    rr = read(folder/'results.json')
    tasks = [(folder,r,manifest[Path(r['trace_file']).with_name('observer.csv').as_posix()]) for r in rr]
    data = [item for row in pool.map(one,tasks) for item in row]
    high = [item for item in data if item['linear_bound']>1e-7]
    assert len(data)==audit['extra_gap_checks'] and len(high)==audit['gaps_above_1e_minus_7']
    assert abs(max(x['linear_bound'] for x in data)-audit['max_gap_bound'])<1e-12
    result = dict(audit_sha256=sha(path),source_sha256=sha(Path(__file__)),samples=len(data),
                  high_linear=high,max_quadratic=max(x['quadratic_bound'] for x in data),
                  max_linear=max(x['linear_bound'] for x in data),
                  scope='Post-hoc objective gap diagnostics only. No change to pass gates or selection.')
    out = folder.parent/(folder.name+'-gap-check.json')
    if out.exists():
        assert read(out)==result
    else:
        with out.open('x',encoding='utf-8') as f:
            json.dump(result,f,indent=2,allow_nan=False)
    print(folder.name,len(data),len(high),result['max_quadratic'],flush=True)


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    parser = argparse.ArgumentParser()
    parser.add_argument('phases',nargs='+')
    parser.add_argument('--workers',default=4,type=int)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]/'outputs/preview-repair-06'
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for name in args.phases:
            check(root/name,pool)
