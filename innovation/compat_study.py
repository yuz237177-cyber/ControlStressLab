"""Register the paired-log study, run the trials, then score sealed decisions."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import random
from unittest.mock import patch
from lab_io import ROOT,OUT,params,read,write,sha,manifest,check,rows,save_csv,now,require_frozen
import holdout
from holdout import study,digest,input_payload
from compatibility import np,assess

DEST=ROOT/'outputs/log-compatibility-03'
PREVIOUS=ROOT/'outputs/log-replay-noise-02/observed-after-repeats.json'
STAGES=('source','match','shift02','shift10','shift50')
DELTA=(0,0,.02,.10,.50)
HEADER=['time_s','reference','measurement','applied_input']


def freeze():
    previous=read(PREVIOUS)
    assert len(previous)==7630
    paths=[ROOT/'docs/LOG_REPLAY_COMPATIBILITY_03_PROTOCOL.md',PREVIOUS,OUT/'frozen/method.json',
           Path(__file__),ROOT/'innovation/compatibility.py',ROOT/'innovation/compat_audit.py']
    reg=DEST/'registration.json'
    cfg=dict(previous=len(previous),first_lock=require_frozen(),runs=1200,files=manifest(paths))
    if not reg.exists():
        assert not DEST.exists()
        write(reg,dict(created=now(),**cfg),immutable=True)
    saved=read(reg)
    saved.pop('created')
    assert saved==cfg
    return sha(reg)


def generate():
    locked=freeze()
    print('registered',locked,flush=True)
    rng=random.Random(381101)
    observed=read(PREVIOUS)
    raw=[]
    for d in range(6):
        for group in range(4):
            for j,bounds in enumerate(((-2,-1),(-1,-.15),(0,0),(.15,1),(1,2))):
                for rep in range(2):
                    mass=.5+1.3*(group+rng.random())/4
                    amp=0. if j==2 else rng.uniform(*bounds)
                    raw.append((d,mass,amp,rng.randint(60,390),rng.randint(30,120),rep))
    jobs=[]
    for b,name in enumerate(STAGES):
        method='PI' if b else 'PID_aw'
        folder=DEST/name
        cases=[]
        for i,(d,m,a,k,w,rep) in enumerate(raw):
            sign=1 if a<0 or (a==0 and rep==0) else -1
            c=study.case(m,d/50,a+sign*DELTA[b],k/50,w/50,(383001 if b else 382001)+i)
            key=digest(input_payload(c))
            assert key not in observed
            observed[key]='log-compatibility-03/'+name
            cases.append(dict(family='pair_check',config=c,input_sha256=key,delay=d))
        write(folder/'plan.json',dict(registration=locked,cases=cases,expected_runs=240,
              input_sha256=[j['input_sha256'] for j in cases],controllers=params()),immutable=True)
        jobs.extend(study.jobs_for(folder,cases,[(method,1 if b else 2,params()[method])]))
    assert len(observed)==8830 and len(jobs)==1200
    write(DEST/'observed-after-compatibility.json',observed,immutable=True)
    return jobs


def run_one(job):
    with patch.object(holdout,'OUT',DEST):
        return holdout.single(job)


def simulate(workers):
    jobs=generate()
    with ProcessPoolExecutor(max_workers=workers) as pool:
        results=list(pool.map(run_one,jobs,chunksize=5))
    shuffled=list(range(len(jobs)))
    random.Random(381102).shuffle(shuffled)
    keys={}
    for b,name in enumerate(STAGES):
        folder=DEST/name
        group=results[240*b:240*(b+1)]
        plan=read(folder/'plan.json')
        assert all(v['status']=='completed' for v in group)
        write(folder/'results.json',group,immutable=True)
        for i,r in enumerate(group):
            assert r['input_sha256']==plan['input_sha256'][i]
            p=DEST/r['trace_file']
            assert sha(p)==r['trace_sha256']
            path=DEST/'signals'/('%04d.csv'%shuffled[240*b+i])
            raw=rows(p)
            assert len(raw)==601 and raw[-1]['applied_input']==''
            save_csv(path,[{k:s[k] for k in HEADER} for s in raw[:600]])
            keys[b,i]=path.name
    mapping=[dict(index=i,stage=STAGES[b],source=keys[0,i],target=keys[b,i],delay=i//40)
             for i in range(240) for b in range(1,5)]
    random.Random(381103).shuffle(mapping)
    save_csv(DEST/'key.csv',mapping)
    write(DEST/'jobs.json',[{k:r[k] for k in ('source','target','delay')} for r in mapping],immutable=True)
    files=[DEST/'key.csv',DEST/'jobs.json',*(DEST/'signals').glob('*.csv')]
    assert len(files)==1202
    write(DEST/'signal-hashes.json',manifest(files),immutable=True)
    print('completed 1200 new trials',flush=True)


def decide(task):
    def load(name):
        return np.loadtxt(DEST/'signals'/name,delimiter=',',skiprows=1)
    verdict=assess(load(task['source']),load(task['target']),task['delay'])
    return {**task,**verdict}


def run(workers):
    lock=freeze()
    check(read(DEST/'signal-hashes.json'))
    p=DEST/'decisions.json'
    if not p.exists():
        with ProcessPoolExecutor(max_workers=workers) as pool:
            result=list(pool.map(decide,read(DEST/'jobs.json'),chunksize=12))
        assert len(result)==960 and freeze()==lock
        write(p,dict(sealed=now(),registration=lock,inputs=sha(DEST/'signal-hashes.json'),
                     decisions=result),immutable=True)
    decision=read(p)
    assert decision['registration']==lock and decision['inputs']==sha(DEST/'signal-hashes.json')
    key=rows(DEST/'key.csv')
    records=[]
    for k,r in zip(key,decision['decisions'],strict=True):
        assert k['source']==r['source'] and k['target']==r['target'] and int(k['delay'])==r['delay']
        b=STAGES.index(k['stage'])
        records.append(dict(index=int(k['index']),stage=k['stage'],shift_N=DELTA[b],
                     incorrect=int((b==1)==bool(r['conflict'])),**r))
    records.sort(key=lambda v:(v['shift_N'],v['index']))
    out=[]
    for name in STAGES[1:]:
        group=[r for r in records if r['stage']==name]
        assert len(group)==240
        counts={field:sum(r[field] for r in group)
                for field in ('conflict','nominal_conflict','grid_conflict','incorrect')}
        out.append(dict(stage=name,shift_N=group[0]['shift_N'],n=len(group),**counts))
    save_csv(DEST/'pairs.csv',records)
    save_csv(DEST/'groups.csv',out)
    write(DEST/'summary.json',dict(decisions=sha(p),groups=out,
            errors=[r for r in records if r['incorrect']]),immutable=True)
    print(out,flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=('simulate','score'))
    parser.add_argument('--workers',type=int,default=8)
    args=parser.parse_args()
    if not __debug__:
        raise RuntimeError('Assertions required')
    (simulate if args.action=='simulate' else run)(args.workers)
