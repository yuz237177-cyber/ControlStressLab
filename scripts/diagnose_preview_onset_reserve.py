"""Post-validation diagnosis of identical force prefixes using the recorded pulse.

Only the offline analyst sees the actual pulse. The lower bound cannot be
used to decide a controller's actions. The original run is never modified.
"""

import csv
import hashlib
import json
import math
from pathlib import Path

import numpy as np
from scipy.linalg import expm
from scipy.signal import cont2discrete, dlsim

ROOT = Path(__file__).resolve().parents[1]/'outputs/preview-repair-05'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def analyze(root, row):
    path = root/row['trace_file']
    assert sha(path) == row['trace_sha256']
    cfg = read(path.with_name('config.json'))
    dt = cfg['conditions']['dt_s']
    force_limit = cfg['conditions']['input_limit']
    assert dt == .02 and force_limit == 5.
    m = cfg['plant']['mass_kg']
    pulse = cfg['disturbance']
    onset = round(pulse['start_s']/dt)
    end = onset + round(pulse['pulse_width_s']/dt)
    with path.open(encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f))
    assert len(rows)==601 and all(float(r['reference'])==.5 for r in rows[25:])
    y = np.array([float(r['output']) for r in rows])
    u = np.array([float(r['applied_input'] or 0) for r in rows])
    d = np.array([float(r['disturbance']) for r in rows])
    assert max(abs(u))<=force_limit+1e-12
    a = np.array([[0.,1.],[-4./m,-.6/m]])
    b = np.array([[0.],[1./m]])
    system = cont2discrete((a,b,np.eye(2),np.zeros((2,1))),dt)
    states = dlsim(system,u+d)[1]
    assert np.max(abs(states[:,0]-y))<1e-10
    # For steps j after k split the zero-order-hold response into
    # free motion, prescribed disturbance, and arbitrary bounded controls.
    mat = expm(np.block([[a,b],[np.zeros((1,3))]])*dt)
    ad, bd = mat[:2,:2],mat[:2,2]
    powers = np.array([np.linalg.matrix_power(ad,j)[0] for j in range(31)])
    impulse = powers[:-1]@bd
    assert min(impulse)>=0.
    radius = np.r_[0.,force_limit*np.cumsum(np.abs(impulse))]
    past = np.r_[0.,np.cumsum(np.where(np.arange(601)>=25,(y-.5)**2,0.))]
    assert abs(math.sqrt(past[600]/575.)/.5-row['nrmse'])<1e-12
    floors = []
    for k in range(onset,min(end+31,600)):
        n = min(31,600-k)
        center = powers[:n]@states[k] + np.r_[0.,np.convolve(d[k:k+n],impulse)[:n-1]]
        lo,hi = center-radius[:n],center+radius[:n]
        for sign,edge in ((-1,lo),(1,hi)):
            expected = dlsim(system,d[k:k+n]+sign*force_limit,x0=states[k])[1][:,0]
            assert max(abs(edge-expected))<1e-10
        assert np.all(lo-1e-10<=y[k:k+n]) and np.all(y[k:k+n]<=hi+1e-10)
        gap = np.maximum(0.,np.maximum(lo-.5,.5-hi)-1e-10)
        bound = math.sqrt((past[k]+float(gap@gap))/575.)/.5
        assert bound<=row['nrmse']+1e-11
        floors.append(dict(time_s=round(k*dt,2), nrmse_floor=bound))
    low = min(range(onset,end),key=y.__getitem__)
    maximum = next((k for k in range(onset,end) if abs(u[k]-5.)<=1e-6),None)
    return dict(case_index=row['case_index'],candidate_id=row['candidate_id'],trace=row['trace_file'],
                trace_sha256=sha(path), nrmse=row['nrmse'], onset_s=round(onset*dt,2), end_s=round(end*dt,2),
                first_max_force_s=round(maximum*dt,2) if maximum is not None else None,
                onset_force_N=u[onset],lowest_error_mm=(y[low]-.5)*1000,lowest_time_s=round(low*dt,2),
                total_mm2_s=past[600]*dt*1e6, through_load_mm2_s=past[end]*dt*1e6,
                after_release_mm2_s=(past[600]-past[end])*dt*1e6,
                first_above=next((p for p in floors if p['nrmse_floor']>.05),None),
                floors=floors)


def main():
    if not __debug__:
        raise RuntimeError('Run with integrity checks enabled')
    phase=ROOT/'fresh'
    audit=read(phase/'independent-raw-audit.json')
    assert audit['passed'] and audit['files_sha256']['fresh/results.json']==sha(phase/'results.json')
    receipt=read(ROOT/'frozen/validation-receipt.json')
    assert receipt['audit_sha256']['fresh']==sha(phase/'independent-raw-audit.json')
    rows=read(phase/'results.json')
    selected={r['case_index'] for r in rows if r['case_index']>=268 or not r['passed']}
    cases=[]
    for row in sorted(rows,key=lambda r:(r['case_index'],r['candidate_id'])):
        if row['case_index'] in selected:
            rec=analyze(ROOT,row)
            cases.append(rec)
            if not row['passed']:
                print(row['case_index'],row['candidate_id'],rec['first_above'])
    assert len(cases)==2*len(selected)
    out=dict(scope='Post hoc, paired nearby onsets and violations in either arm. Keep controls before k, '
                   'use actual exogenous pulse offline, relax every later command to +/-5 N and minimize '
                   'each position error independently over up to 0.6 s. Ignore all later errors. '
                   'This bound depends on the command prefix, not a universal impossibility statement.',
             fresh_audit_sha256=sha(phase/'independent-raw-audit.json'),code_sha256=sha(Path(__file__)),
             dt_s=.02,lookahead_s=.6,limit_N=5.,cases=cases)
    target=ROOT/'prefix-floor.json'
    if target.exists():
        assert read(target)==out
    else:
        target.write_text(json.dumps(out,indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
