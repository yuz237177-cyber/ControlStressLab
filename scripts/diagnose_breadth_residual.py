"""Offline decomposition of the guard residual. No controller imports, no online states."""
import argparse
import csv
import json
from hashlib import sha256
from pathlib import Path
import sys
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs/preview-breadth-09'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def raw(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def save(path,data):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(data[0]))
        w.writeheader()
        w.writerows(data)


def position(mass,force):
    t=np.arange(len(force)+1)*.02
    rate=.3/mass
    frequency=np.sqrt(4/mass-rate**2)
    response=.25*(1-np.exp(-rate*t)*(np.cos(frequency*t)+rate*np.sin(frequency*t)/frequency))
    return np.convolve(force,np.r_[0.,np.diff(response)])[:len(force)]


def inspect(case,r):
    p=OUT/r['trace_file']
    assert digest(p)==r['trace_sha256'] and r['input_sha256']==case['input_sha256']
    payload=read(p.with_name('input.json'))
    trace=raw(p)
    log=raw(p.with_name('observer.csv'))
    m=payload['plant']['mass_kg']
    estimate=r['estimated_mass']
    n=len(log)
    delay=round(payload['measurement_delay_s']/.02)
    u=np.array([float(v['applied_input']) for v in trace[:-1]])
    noise=np.asarray(payload['noise'][:-1])
    force=payload['disturbance'][:-1]
    # Measurement minus unforced prediction = response to load + mass mismatch + noise.
    d=position(m,force)
    mismatch=position(m,u)-position(estimate,u)
    confirmed=next((k for k,v in enumerate(log) if v['reserve_confirmed_before']=='True'), None)
    output=[]
    idx=case['global_index']
    for k,v in enumerate(log):
        if int(v['guard_arm'])==40:
            assert float(v['guard_boost'])==0.
            continue
        j=k-delay
        z=d[j]+mismatch[j]+noise[j]
        measured=float(trace[k]['measurement'])-float(trace[k]['reference'])
        err=z-float(v['guard_residual'])
        assert abs(err)<1e-10
        expected=int(v['guard_arm'])==45 and v['guard_enabled']=='True' and z<=-.010
        assert (.045 if expected else 0.)==float(v['guard_boost'])
        output.append(dict(k=k,time_s=k/50,load=force[k],measurement_error_mm=measured*1000,
             tracking_error_mm=1000*(float(trace[k]['output'])-float(trace[k]['reference'])),
             open_response_mm=d[j]*1000,mismatch_mm=mismatch[j]*1000,noise_mm=noise[j]*1000,
             residual_mm=1000*z,reconstruction_error_mm=1000*err,boost_mm=45 if expected else 0,
             enabled=v['guard_enabled'],target_mm=float(v['effective_target'])*1000,
             estimated_force_N=v['estimated_disturbance'],confirmed=v['reserve_confirmed_before']))
    if idx in (402,456):
        save(OUT/('residual-%03d.csv'%idx),output)
    boost=[v for v in output if v['boost_mm']]
    a=case['config']['disturbance']
    stop=round(50*(a['start_s']+a['pulse_width_s']))
    return dict(index=idx,family=case['family'],mass=m,estimate=estimate,amplitude=a['amplitude'],start=a['start_s'],
           width=a['pulse_width_s'],seed=case['config']['conditions']['seed'],input_sha256=r['input_sha256'],
           nrmse=r['nrmse'],passed=r['passed'],first_confirm_k=confirmed,checked=len(output),
           max_reconstruction_error_mm=max((abs(v['reconstruction_error_mm']) for v in output),default=0.),
           max_model_mismatch_mm=max((abs(v['mismatch_mm']) for v in output),default=0.),
           boost_steps=len(boost),already_above=sum(v['measurement_error_mm']>=0 for v in boost),
           above_10mm=sum(v['measurement_error_mm']>=10 for v in boost),
           after_release=sum(v['k']>=stop for v in boost) if a['amplitude'] else 0)


def run(groups):
    data=[]
    for name in groups:
        p=OUT/name
        cases=read(p/'plan.json')['cases']
        rr=read(p/'results.json')
        data.extend(inspect(cases[r['case_index']],r) for r in rr if r['candidate_id']==14546)
    data.sort(key=lambda r:r['index'])
    fields=('checked','boost_steps','already_above','above_10mm','after_release')
    def totals(g):
        return {k:sum(x[k] for x in g) for k in fields}
    summary=dict(inputs=len(data),python=sys.version.split()[0],source_sha256=digest(Path(__file__)),
                 scope='Offline linear decomposition, measured errors use arrived noisy position relative to external reference',
                 groups=groups,overall=totals(data),failed=totals([r for r in data if not r['passed']]),
                 worst_error_mm=max(v['max_reconstruction_error_mm'] for v in data))
    for group in groups:
        summary[group]=totals([r for r in data if r['family']==group])
    print(summary,flush=True)
    for v in data:
        if v['index'] in (402,456):
            print(v['index'],v['first_confirm_k'],totals([v]),flush=True)
    if len(data)==670:
        assert [v['index'] for v in data]==list(range(670))
        save(OUT/'residual-diagnostics.csv',data)
        (OUT/'residual-check.json').write_text(json.dumps(summary,indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    if not __debug__ or sys.version_info[:3]!=(3,9,13):
        raise RuntimeError('Use independent Python 3.9.13')
    ap=argparse.ArgumentParser()
    ap.add_argument('--dose-only',action='store_true')
    run(['dose'] if ap.parse_args().dose_only else ['grid','edges','dose','noise'])
