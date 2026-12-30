"""Signal-only forecasts. The workers receive one log and fixed target presets."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path
from functools import partial

from lab_io import ROOT, OUT, CORE, EXTRA, params, sha, read, write, now, check, manifest, require_frozen
import numpy as np
from log_replay import HEADER, MODES, identify, predict
from controlstresslab.benchmark_design import controller_for


def worker(task):
    path,delay,targets,dest=task
    with path.open(encoding='utf-8-sig') as f:
        assert tuple(f.readline().strip().split(','))==HEADER
        log=np.loadtxt(f,delimiter=',')
    fitted=identify(log,delay)
    result={}
    arrays={}
    for name,config in targets.items():
        block,scores=predict(log,delay,partial(controller_for,name,config))
        result[name]=scores
        arrays[name]=block
    temp=dest.with_suffix('.tmp.npz')
    np.savez_compressed(temp,**arrays)
    temp.replace(dest)
    return dict(fit=asdict(fitted),scores=result,sha256=sha(dest),file=dest.name)


def run(stage,workers):
    base=OUT/stage
    check(read(OUT/'registration.json')['files'])
    lock=require_frozen() if stage=='fresh' else None
    index=base/'predictions.json'
    if index.exists():
        for record in read(index)['records']:
            assert sha(base/'predictions'/record['file'])==record['sha256']
        print(stage,'already sealed')
        return
    jobs=read(base/'jobs.json')
    conf=params()
    dest=base/'predictions'
    dest.mkdir(exist_ok=True)
    files=read(base/'signal-hashes.json')
    def verify():
        check({k:v for k,v in files.items() if not k.endswith('truth-index.csv')})
    verify()
    tasks=[]
    for job in jobs:
        targets={b:conf[b] for a,b in CORE+EXTRA if a==job['source']}
        name=job['file']
        tasks.append((base/'signals'/name,job['delay'],targets,dest/Path(name).with_suffix('.npz')))
    data=[]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for j,r in zip(jobs,pool.map(worker,tasks,chunksize=4)):
            data.append(dict(index=j['index'],source=j['source'],delay=j['delay'],file=r['file'],
                             fit=r['fit'],scores=r['scores'],sha256=r['sha256'],signal=j['file']))
            if len(data)%500==0 or len(data)==len(jobs):
                print(stage,len(data),'/',len(jobs),flush=True)
    verify()
    check(read(OUT/'registration.json')['files'])
    if lock:
        assert require_frozen()==lock
    count=sum(len(r['scores']) for r in data)
    assert count==(6700 if stage=='development' else 1440)
    write(index,dict(sealed=now(),modes=list(MODES),pairs=count,records=data,
                     frozen_sha256=lock,signal_index_sha256=sha(base/'signal-hashes.json')),immutable=True)
    print('sealed',count,sha(index),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('stage',choices=('development','fresh'))
    parser.add_argument('--workers',type=int,default=10)
    args=parser.parse_args()
    run(args.stage,args.workers)
