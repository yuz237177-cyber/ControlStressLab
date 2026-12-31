"""Freeze, generate blinded pairs, compute diagnoses, then unblind this synthetic study."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
import csv
from functools import lru_cache
import io
from pathlib import Path
import random
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'innovation'))
from lab_io import ROOT,CONFIG,check,sha,manifest,now,params,read,write,rows,save_csv
from controlstresslab.tuning_protocol import input_payload,digest
from controlstresslab.experiment import plant_for_config
from controlstresslab.benchmark_design import controller_for
from detector import CLASSES,classify,np

OUT=ROOT/'outputs/log-diagnosis-04'
PRIOR=HERE/'observed-before.txt'
LOCAL_INDEX=ROOT/'outputs/log-compatibility-03/observed-after-compatibility.json'
STAGES=('source','normal','bias_small','bias_large','delay_small','delay_large',
        'load_small','load_large','friction_small','friction_large')
KEYS=('gated','profile','nominal')
RAW=('time_s','reference','output','measurement','requested_input','applied_input','disturbance')
KEEP=(0,1,3,5)
BASE=read(CONFIG)
PRESETS=params()


def previous():
    keys=PRIOR.read_text(encoding='ascii').splitlines()
    assert keys==sorted(set(keys)) and len(keys)==8830
    if LOCAL_INDEX.exists():
        assert sha(LOCAL_INDEX)==read(LOCAL_INDEX.with_name('independent-check.json'))['files'][LOCAL_INDEX.name]
        values=read(LOCAL_INDEX)
        assert set(values)==set(keys)
        return values
    return dict.fromkeys(keys,'observed before log-diagnosis-04')


def freeze():
    paths=[CONFIG,PRIOR,ROOT/'docs/LOG_DIAGNOSIS_04_PROTOCOL.md',
           ROOT/'docs/LOG_REPLAY_COMPATIBILITY_03_PROTOCOL.md',
           ROOT/'docs/LOG_DIAGNOSIS_04_CORRECTION.md',ROOT/'scripts/audit_preview_convex.py']
    paths.extend((ROOT/'src/controlstresslab').glob('*.py'))
    paths.extend(HERE/n for n in ('study.py','detector.py','audit_raw.py','audit_gate.py','audit_decisions.py'))
    paths.extend(ROOT/'innovation'/n for n in ('compatibility.py','lab_io.py','independent.py'))
    paths.extend(ROOT/'scripts'/n for n in ('audit_preview_tenth_second.py','check_compensation_evidence.py'))
    path=OUT/'frozen.json'
    files=manifest(paths)
    if not path.exists():
        assert not OUT.exists()
        previous()
        write(path,dict(utc=now(),files=files,runs=2400,pairs=2160,prior=8830,
                       presets=PRESETS,primary='gated',scope='synthetic offline single change'),immutable=True)
    saved=read(path)
    assert files==saved['files'] and saved['presets']==PRESETS
    return sha(path)


def config(r):
    c=deepcopy(BASE)
    c['plant'].update(mass_kg=r['mass'],damping_N_s_m=r['damping'])
    c['disturbance'].update(amplitude=r['amplitude'],start_s=r['start']/50,pulse_width_s=r['width']/50)
    c['conditions'].update(measurement_delay_s=r['delay']/50,seed=r['seed'])
    return c


def payload(r):
    data=input_payload(config(r))
    if r['bias']:
        data['sensor_bias_m']=r['bias']
    return data


def design():
    lock=freeze()
    past=previous()
    assert len(past)==8830
    rng=random.Random(391101)
    ids=list(range(2400))
    random.Random(391102).shuffle(ids)
    trials=[]
    tasks=[]
    key=[]
    for i in range(240):
        d=i//40
        group=i//10%4
        level=i//2%5
        m=.5+1.3*(group+rng.random())/4
        a=0. if level==2 else rng.uniform(*[(-2,-1),(-1,-.15),None,(.15,1),(1,2)][level])
        start,width=rng.randint(60,390),rng.randint(30,120)
        rep_sign=1 if i%2==0 else -1
        source=None
        for j,stage in enumerate(STAGES):
            r=dict(id='%04d'%ids[len(trials)],index=i,stage=stage,method='PI' if j else 'PID_aw',
                   mass=m,delay=d,declared=d,amplitude=a,start=start,width=width,
                   seed=(393001 if j else 392001)+i,bias=0.,damping=.6)
            if j in (2,3):
                r['bias']=rep_sign*(.002 if j==2 else .01)
            if j in (4,5):
                r['delay']+=(1 if d<=2 else -1)*(j-3)
            if j in (6,7):
                r['amplitude']+=(1 if a<0 else -1 if a>0 else rep_sign)*(.02 if j==6 else .10)
            if j in (8,9):
                r['damping']=.65 if j==8 else .80
            h=digest(payload(r))
            assert h not in past
            past[h]='log-diagnosis-04/'+r['id']
            r['input_sha256']=h
            trials.append(r)
            if j==0:
                source=r['id']
            else:
                task=dict(source=source,target=r['id'],declared=d)
                tasks.append(task)
                key.append(dict(index=i,stage=stage,truth=stage.split('_')[0],**task))
    assert len(past)==11230 and len(tasks)==2160
    random.Random(391103).shuffle(tasks)
    attempt=OUT.with_name('log-diagnosis-04-attempt-01')
    if attempt.exists():
        assert sha(attempt/'frozen.json')=='3625532e74bbae10e1852c9b9d29fe6fb3b48c5f44b881577ba854a6972d85e3'
        assert read(attempt/'plan.json')['runs']==trials
        assert read(attempt/'key.json')==key and read(attempt/'jobs.json')==tasks
        assert not (attempt/'decisions.json').exists()
    write(OUT/'plan.json',dict(frozen_sha256=lock,runs=trials,prior=8830,overlap=0),immutable=True)
    write(OUT/'jobs.json',tasks,immutable=True)
    write(OUT/'key.json',key,immutable=True)
    write(OUT/'observed-after-diagnosis.json',past,immutable=True)
    return trials


def log_bytes(header,records):
    buffer=io.StringIO(newline='')
    writer=csv.writer(buffer)
    writer.writerow(header)
    writer.writerows(records)
    return buffer.getvalue().encode('utf-8-sig')


def run_one(r):
    c=config(r)
    plant=plant_for_config(c)
    ctl=controller_for(r['method'],PRESETS[r['method']])
    plant.reset()
    ctl.reset()
    if hasattr(ctl,'configure_sampling'):
        ctl.configure_sampling(.02,r['delay']*.02)
    data=payload(r)
    assert digest(data)==r['input_sha256']
    samples=[]
    raw=[]
    for k in range(600):
        ref=data['reference'][k]
        load=data['disturbance'][k]
        y=float(plant.output)
        samples.append(y+data['noise'][k]+r['bias'])
        z=samples[k-r['delay']] if k>=r['delay'] else 0.
        req=float(ctl.command(ref,z,.02))
        u=min(5.,max(-5.,req))
        ctl.observe_applied(u)
        raw.append((k/50,ref,y,z,req,u,load))
        plant.advance(u,load,.02)
    assert np.isfinite(raw).all() and max(abs(s[2]) for s in raw)<20
    signal=[[v[i] for i in KEEP] for v in raw]
    paths=[]
    for folder,header,records in [('raw',RAW,raw),('signals',[RAW[j] for j in KEEP],signal)]:
        path=OUT/folder/(r['id']+'.csv')
        body=log_bytes(header,records)
        if path.exists():
            assert path.read_bytes()==body
        else:
            with path.open('xb') as stream:
                stream.write(body)
        paths.append(path)
    return paths


def simulate(workers):
    trials=design()
    print('frozen',freeze(),flush=True)
    for folder in ('signals','raw'):
        (OUT/folder).mkdir(exist_ok=True)
    files=[OUT/k for k in ('frozen.json','plan.json','jobs.json','key.json','observed-after-diagnosis.json')]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for n,paths in enumerate(pool.map(run_one,trials,chunksize=10),1):
            files.extend(paths)
            if n%400==0:
                print(n,'/ 2400',flush=True)
    freeze()
    write(OUT/'simulations.json',dict(runs=2400,files=manifest(files)),immutable=True)


@lru_cache(maxsize=250)
def load_signal(tag):
    return np.loadtxt(OUT/'signals'/(tag+'.csv'),delimiter=',',skiprows=1)


def forecast(job):
    a,b,d=job['source'],job['target'],job['declared']
    return {**job,**classify(load_signal(a),load_signal(b),d)}


def predict(workers):
    lock=freeze()
    check(read(OUT/'simulations.json')['files'])
    path=OUT/'decisions.json'
    if path.exists():
        assert read(path)['frozen_sha256']==lock
        return
    saved=[]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for n,record in enumerate(pool.map(forecast,read(OUT/'jobs.json'),chunksize=8),1):
            saved.append(record)
            if n%360==0:
                print(n,'/ 2160 predictions',flush=True)
    assert len(saved)==2160 and freeze()==lock
    write(path,dict(sealed=now(),frozen_sha256=lock,simulation_sha256=sha(OUT/'simulations.json'),
                    records=saved),immutable=True)


def summarize(records,key):
    table={a:{b:0 for b in CLASSES} for a in CLASSES}
    out=[]
    for r in records:
        table[r['truth']][r[key]]+=1
    for group in STAGES[1:]:
        g=[r for r in records if r['stage']==group]
        correct=sum(r['truth']==r[key] for r in g)
        misses=sum(r['truth']!='normal' and r[key]=='normal' for r in g)
        false=sum(r['truth']=='normal' and r[key]!='normal' for r in g)
        out.append(dict(method=key,stage=group,n=len(g),correct=correct,miss=misses,
                   false_alarm=false,wrong_cause=len(g)-correct-misses-false))
    macro=sum(table[k][k]/sum(table[k].values()) for k in CLASSES)/5
    return dict(method=key,confusion=table,balanced_accuracy=macro,correct=sum(r['correct'] for r in out),
                false_alarm=out[0]['false_alarm'],miss=sum(r['miss'] for r in out),
                wrong_cause=sum(r['wrong_cause'] for r in out)),out


def score():
    saved=read(OUT/'decisions.json')
    assert freeze()==saved['frozen_sha256'] and saved['simulation_sha256']==sha(OUT/'simulations.json')
    check(read(OUT/'simulations.json')['files'])
    choices={(r['source'],r['target']):r for r in saved['records']}
    records=[]
    for k in read(OUT/'key.json'):
        pred=choices.pop((k['source'],k['target']))
        assert k['declared']==pred['declared']
        records.append({**k,**pred})
    assert len(records)==2160 and not choices
    summary,groups=[],[]
    for key in KEYS:
        totals,by_stage=summarize(records,key)
        assert sum(totals[k] for k in ('correct','false_alarm','miss','wrong_cause'))==2160
        summary.append(totals)
        groups.extend(by_stage)
    for name,values in [('pairs',records),('groups',groups),('errors',[r for r in records if
                       any(r[k]!=r['truth'] for k in KEYS)])]:
        path=OUT/(name+'.csv')
        body=log_bytes(values[0].keys(),[r.values() for r in values])
        if path.exists():
            assert path.read_bytes()==body
        else:
            with path.open('xb') as stream:
                stream.write(body)
    files=manifest(OUT/k for k in ('decisions.json','pairs.csv','groups.csv','errors.csv'))
    write(OUT/'summary.json',dict(methods=summary,files=files),immutable=True)
    print(summary,flush=True)


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    p=argparse.ArgumentParser()
    p.add_argument('stage',choices=['freeze','simulate','predict','score'])
    p.add_argument('--workers',type=int,default=8)
    args=p.parse_args()
    if args.stage=='freeze':
        print(freeze())
    elif args.stage=='score':
        score()
    else:
        (simulate if args.stage=='simulate' else predict)(args.workers)
