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

from audit_preview_evidence_guard import read,rows,sha,GAPS,schedule,six,offset
from unittest.mock import patch
from check_preview_release_gap import bounds


def one(task):
    with patch.object(six,"offset",offset):
        return compute(task)


def compute(task):
    folder,r,manifest = task
    path = (folder.parent/r['trace_file']).with_name('observer.csv')
    assert sha(path)==manifest
    log = rows(path)
    events,_ = schedule(r,log,rows(path.with_name('trace.csv')))
    times = set(GAPS).union(events)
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
    root = Path(__file__).resolve().parents[1]/'outputs/preview-repair-08'
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for name in args.phases:
            check(root/name,pool)
