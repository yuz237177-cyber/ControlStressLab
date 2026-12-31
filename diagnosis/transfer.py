"""Prospective 04B validation. Reuse all simulation, sensor and scoring code from study 04."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import random
import study
from study import (ROOT, HERE, read, write, sha, digest, payload, manifest, now, check, rows,
                   save_csv, CLASSES, run_one, forecast, load_signal)
from refit_exploration import refit

BASE=ROOT/'outputs/log-diagnosis-04'
OUT=ROOT/'outputs/log-diagnosis-04b'
STAGES=('source','normal','bias_medium','delay_minus','delay_plus','load_medium','friction_low','friction_high')
EXTRAS=('lag_mass','friction_mass','refit_lag','lag_rms_mm','friction_rms_mm')
PRIOR=BASE/'observed-after-diagnosis.json'


def freeze():
    f=read(BASE/'frozen.json')
    check(f['files'])
    assert read(BASE/'plan-check.json')['files'][PRIOR.name]==sha(PRIOR)
    paths=[BASE/n for n in ('frozen.json','decisions.json','pairs.csv','plan-check.json',
                             'decision-check.json','refit-exploration.json')]
    paths+=[HERE/n for n in ('transfer.py','refit_exploration.py','audit_plan.py','audit_transfer.py')]
    paths+=[PRIOR,ROOT/'docs/LOG_DIAGNOSIS_04B_PROTOCOL.md']
    files=f['files']|manifest(paths)
    p=OUT/'frozen.json'
    if not p.exists():
        assert not OUT.exists()
        write(p,dict(utc=now(),files=files,prior=11230,runs=960,pairs=840),immutable=True)
    assert read(p)['files']==files
    return sha(p)


def plan():
    lock=freeze()
    print('registered',lock,flush=True)
    rng=random.Random(401101)
    prior=read(PRIOR)
    assert len(prior)==11230
    ids=list(range(960))
    random.Random(401102).shuffle(ids)
    runs=[]
    key=[]
    jobs=[]
    for i in range(120):
        d=1+i//30
        mass=.5+1.3*(i//10%3+rng.random())/3
        bounds=((-2,-1),(-1,-.15),None,(.15,1),(1,2))[i//2%5]
        a=rng.uniform(*bounds) if bounds else 0.
        t,w=rng.randint(60,390),rng.randint(30,120)
        sign=1 if i%2==0 else -1
        for j,stage in enumerate(STAGES):
            amplitude=a
            if stage=='load_medium':
                amplitude+=.035*(-1 if a>0 else 1 if a<0 else sign)
            tag='%04d'%ids[len(runs)]
            r=dict(id=tag,index=i,stage=stage,method='PI' if j else 'PID_aw',mass=mass,declared=d,
                   delay=d+{'delay_minus':-1,'delay_plus':1}.get(stage,0),
                   start=t,width=w,amplitude=amplitude,bias=.003*sign if j==2 else 0.,
                   damping={'friction_low':.63,'friction_high':.72}.get(stage,.6),seed=(403001 if j else 402001)+i)
            h=digest(payload(r))
            assert h not in prior
            prior[h]='log-diagnosis-04b/'+tag
            r['input_sha256']=h
            runs.append(r)
            if j==0:
                src=tag
            else:
                task=dict(source=src,target=tag,declared=d)
                key.append(dict(index=i,stage=stage,truth=stage.split('_')[0],**task))
                jobs.append(task)
    random.Random(401103).shuffle(jobs)
    assert len(prior)==12190
    write(OUT/'plan.json',dict(frozen_sha256=lock,runs=runs,prior=11230,overlap=0),immutable=True)
    write(OUT/'jobs.json',jobs,immutable=True)
    write(OUT/'key.json',key,immutable=True)
    write(OUT/'observed-after-transfer.json',prior,immutable=True)
    return runs


def setup():
    study.OUT=OUT
    load_signal.cache_clear()


def diagnose(job):
    r=forecast(job)
    r.update(refined=r['profile'],**dict.fromkeys(EXTRAS,''))
    if r['profile'] in ('delay','friction'):
        q=refit(tuple(r[k] for k in ('source','target','declared','mass','delay_mm','friction_mm')))
        r.update(refined=q['choice'],**{k:q[k] for k in EXTRAS})
    return r


def compute(workers):
    runs=plan()
    for f in ('raw','signals'):
        (OUT/f).mkdir(exist_ok=True)
    files=[OUT/n for n in ('plan.json','key.json','jobs.json','observed-after-transfer.json','frozen.json')]
    with ProcessPoolExecutor(max_workers=workers,initializer=setup) as pool:
        for paths in pool.map(run_one,runs,chunksize=8):
            files.extend(paths)
        write(OUT/'simulations.json',dict(runs=len(runs),files=manifest(files)),immutable=True)
        print('960 simulations saved',flush=True)
        if not (OUT/'decisions.json').exists():
            predictions=list(pool.map(diagnose,read(OUT/'jobs.json'),chunksize=6))
            assert len(predictions)==840
            write(OUT/'decisions.json',dict(sealed=now(),frozen_sha256=freeze(),
                  simulation_sha256=sha(OUT/'simulations.json'),records=predictions),immutable=True)
    print('840 predictions sealed')


def score():
    sealed=read(OUT/'decisions.json')
    assert sealed['frozen_sha256']==freeze() and sealed['simulation_sha256']==sha(OUT/'simulations.json')
    check(read(OUT/'simulations.json')['files'])
    table={v['target']:v for v in sealed['records']}
    pairs=[]
    for key in read(OUT/'key.json'):
        v=table.pop(key['target'])
        assert key['source']==v['source'] and key['declared']==v['declared']
        assert (v['profile']=='normal')==(v['refined']=='normal')
        pairs.append({**key,**v})
    assert len(pairs)==840 and not table
    groups=[]
    for label in ['all','delay_or_friction',*STAGES[1:]]:
        g=[v for v in pairs if label in ('all',v['stage']) or
           (label=='delay_or_friction' and v['truth'] in ('delay','friction'))]
        groups.append(dict(stage=label,n=len(g),profile=sum(v['truth']==v['profile'] for v in g),
                    refined=sum(v['truth']==v['refined'] for v in g),
                    fixed=sum(v['profile']!=v['truth']==v['refined'] for v in g),
                    worse=sum(v['profile']==v['truth']!=v['refined'] for v in g)))
    for name,g in [('groups',groups),('pairs',pairs)]:
        path=OUT/(name+'.csv')
        if path.exists():
            assert rows(path)==[{k:str(v) for k,v in r.items()} for r in g]
        else:
            save_csv(path,g)
    macro={}
    for key in ('profile','refined'):
        macro[key]=sum(sum(r[key]==r['truth']==c for r in pairs)/sum(r['truth']==c for r in pairs)
                       for c in CLASSES)/5
    hashes=manifest(OUT/n for n in ('decisions.json','groups.csv','pairs.csv'))
    write(OUT/'summary.json',dict(groups=groups,balanced_accuracy=macro,files=hashes),immutable=True)
    print(groups,macro)


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    p=argparse.ArgumentParser()
    p.add_argument('stage',choices=['freeze','compute','score'])
    p.add_argument('--workers',type=int,default=8)
    args=p.parse_args()
    if args.stage=='compute':
        compute(args.workers)
    elif args.stage=='score':
        score()
    else:
        print(freeze())
