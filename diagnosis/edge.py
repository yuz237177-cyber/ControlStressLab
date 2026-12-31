"""04C: unchanged prospective attribution rules, reported lag of five samples only."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import argparse
import random

import study
import transfer
from study import ROOT,HERE,read,write,sha,manifest,check,now,digest,payload,run_one

PREV=ROOT/'outputs/log-diagnosis-04b'
OUT=ROOT/'outputs/log-diagnosis-04c'
PRIOR=PREV/'observed-after-transfer.json'
STAGES=('source','normal','bias_small','delay_minus','delay_minus_two',
        'load_small','friction_low','friction_high')


def freeze():
    files=read(PREV/'frozen.json')['files']
    check(files)
    assert read(PREV/'transfer-check.json')['files'][PRIOR.name]==sha(PRIOR)
    files.update(manifest([PRIOR,PREV/'frozen.json',PREV/'transfer-check.json',PREV/'summary.json',
                           ROOT/'docs/LOG_DIAGNOSIS_04C_PROTOCOL.md',HERE/'edge.py',HERE/'audit_edge.py']))
    p=OUT/'frozen.json'
    if not p.exists():
        assert not OUT.exists()
        write(p,dict(utc=now(),files=files,prior=12190,runs=960,pairs=840),immutable=True)
    assert read(p)['files']==files
    return sha(p)


def plan():
    lock=freeze()
    print('registered',lock,flush=True)
    prev=read(PRIOR)
    assert len(prev)==12190
    rng=random.Random(411101)
    ids=list(range(960))
    random.Random(411102).shuffle(ids)
    runs,key,jobs=[],[],[]
    for i in range(120):
        m=.5+1.3*(i//30+rng.random())/4
        bounds=((-2,-1),(-1,-.15),None,(.15,1),(1,2))[i//6%5]
        a=rng.uniform(*bounds) if bounds else 0.
        t,w=rng.randint(60,390),rng.randint(30,120)
        sign=(-1)**(i%2)
        for j,stage in enumerate(STAGES):
            tag='%04d'%ids[len(runs)]
            delta=.02*(-1 if a>0 else 1 if a<0 else sign) if j==5 else 0.
            r=dict(id=tag,index=i,stage=stage,method='PI' if j else 'PID_aw',mass=m,declared=5,
                   delay={3:4,4:3}.get(j,5),start=t,width=w,amplitude=a+delta,
                   bias=.002*sign if j==2 else 0.,damping={6:.65,7:.8}.get(j,.6),
                   seed=(413001 if j else 412001)+i)
            h=digest(payload(r))
            assert h not in prev
            prev[h]='log-diagnosis-04c/'+tag
            r['input_sha256']=h
            runs.append(r)
            if j==0:
                src=tag
            else:
                job=dict(source=src,target=tag,declared=5)
                jobs.append(job)
                key.append(dict(index=i,stage=stage,truth=stage.split('_')[0],**job))
    random.Random(411103).shuffle(jobs)
    assert len(prev)==13150
    write(OUT/'plan.json',dict(frozen_sha256=lock,runs=runs,prior=12190,overlap=0),immutable=True)
    write(OUT/'jobs.json',jobs,immutable=True)
    write(OUT/'key.json',key,immutable=True)
    write(OUT/'observed-after-transfer.json',prev,immutable=True)
    return runs


def setup():
    transfer.OUT=OUT
    transfer.setup()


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
            forecasts=list(pool.map(transfer.diagnose,read(OUT/'jobs.json'),chunksize=6))
            assert len(forecasts)==840
            write(OUT/'decisions.json',dict(sealed=now(),frozen_sha256=freeze(),
                  simulation_sha256=sha(OUT/'simulations.json'),records=forecasts),immutable=True)
    print('840 predictions sealed')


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
        transfer.OUT,transfer.STAGES,transfer.freeze=OUT,STAGES,freeze
        transfer.score()
    else:
        print(freeze())
