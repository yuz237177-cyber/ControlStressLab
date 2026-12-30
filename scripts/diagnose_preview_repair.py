"""Optimistic position-error floor with an unchanged command prefix.

Post hoc only. No controller import. For each cutoff allow arbitrary independent
bounded inputs from that sample onward. Retain errors to the cutoff plus a
pointwise reachable-interval floor for at most the next 0.60 seconds.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

import numpy as np
from scipy.linalg import expm
from scipy.signal import cont2discrete, dlsim


ROOT = Path(__file__).resolve().parents[1]/'outputs/preview-repair-04'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def diagnose(root, record):
    trace = root/record['trace_file']
    assert digest(trace) == record['trace_sha256']
    cfg = read(trace.with_name('config.json'))
    dt = cfg['conditions']['dt_s']
    limit = cfg['conditions']['input_limit']
    assert dt == .02 and limit == 5.
    mass = cfg['plant']['mass_kg']
    d = cfg['disturbance']
    assert d['amplitude'] != 0.
    end = round((d['start_s']+d['pulse_width_s'])/dt)
    with trace.open(encoding='utf-8', newline='') as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 601
    y = np.array([float(r['output']) for r in rows])
    u = np.array([float(r['applied_input'] or 0) for r in rows])
    load = np.array([float(r['disturbance']) for r in rows])
    assert max(abs(u)) <= limit+1e-12 and np.all(load[end:] == 0)
    assert all(float(r['reference']) == .5 for r in rows[25:])
    a = np.array([[0., 1.], [-4./mass, -.6/mass]])
    b = np.array([[0.], [1./mass]])
    system = cont2discrete((a, b, np.eye(2), np.zeros((2, 1))), dt)
    state = dlsim(system, u + load)[1]
    assert np.max(abs(state[:, 0]-y)) < 1e-10
    transition = expm(np.block([[a,b], [np.zeros((1,3))]])*dt)
    ad, bd = transition[:2,:2], transition[:2,2]
    # y(k+j) = e1 A^j x(k) + sum_i e1 A^(j-1-i) B u(k+i).
    powers = np.array([np.linalg.matrix_power(ad, j)[0] for j in range(31)])
    impulse = powers[:-1]@bd
    radius = np.r_[0., limit*np.cumsum(abs(impulse))]
    assert np.all(impulse >= 0.)  # enables a separate +/- limit propagation check
    scores = []
    for k in range(end, min(end+31, 600)):
        n = min(31, 600-k)
        center = powers[:n]@state[k]
        lo, hi = center-radius[:n], center+radius[:n]
        for sign, edge in ((-1,lo), (1,hi)):
            expected = dlsim(system, np.full(n, sign*limit), x0=state[k])[1][:,0]
            assert np.max(abs(expected-edge)) < 1e-10
        assert np.all(lo-1e-10 <= y[k:k+n]) and np.all(y[k:k+n] <= hi+1e-10)
        # Subtract an outward numerical allowance before computing the floor.
        gap = np.maximum(0., np.maximum(lo-.5, .5-hi)-1e-10)
        past = math.fsum((v-.5)**2 for v in y[25:k])
        floor = math.sqrt((past+float(gap@gap))/575.)/.5
        assert floor <= record['nrmse']+1e-11
        scores.append(dict(first_free_sample=k, time_s=round(k*dt, 2),
                           offset_ms=(k-end)*20, nrmse_floor=floor))
    first = next((r for r in scores if r['nrmse_floor'] > .05), None)
    return dict(candidate_id=record['candidate_id'], case_index=record['case_index'],
                trace=record['trace_file'], trace_sha256=digest(trace), original_nrmse=record['nrmse'],
                pulse_end_s=round(end*dt, 2), first_above=first, after_200ms=scores[10], scores=scores)


def main(root):
    if not __debug__:
        raise RuntimeError('Run with assertion checking enabled')
    folder = root/'fresh'
    audit = read(folder/'independent-raw-audit.json')
    assert audit['passed'] and audit['files_sha256']['fresh/results.json'] == digest(folder/'results.json')
    cases = [diagnose(root, r) for r in read(folder/'results.json')
             if r['candidate_id'] and r['nrmse'] > .05]
    report = dict(scope='Post hoc unchanged prefix, arbitrary bounded future actions, '
                        'original 575 intervals. Numerical lower bound only, not an impossibility result for other policies.',
                  dt_s=.02, lookahead_s=.6, limit_N=5., cases=sorted(cases, key=lambda r:r['case_index']))
    (root/'prefix-floor.json').write_text(json.dumps(report, indent=2, allow_nan=False), encoding='utf-8')
    for item in cases:
        print(item['case_index'], item['first_above'], item['after_200ms'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, nargs='?', default=ROOT)
    main(parser.parse_args().root.resolve())
