"""Independent equation and score checks. Run under Python 3.9 without project PYTHONPATH."""
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import argparse
import csv
import json
import math
import os
from pathlib import Path
import sys
for key in ('MKL_NUM_THREADS','OPENBLAS_NUM_THREADS','OMP_NUM_THREADS'):
    os.environ[key]='1'

import numpy as np
from scipy.linalg import toeplitz
from scipy.signal import cont2discrete
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs/log-replay-01'
sys.path.insert(0,str(ROOT/'scripts'))
import audit_preview_tenth_second as base
from check_compensation_evidence import Oracle
from audit_preview_tenth_second import read,sha,identity
PRESETS={v['name']:v['parameters'] for v in read(ROOT/'configs/experiment-second-order-nominal.json')['controllers']}
MODES=['tape','oneway','nominal','fit','low','high']


def rows(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def emit(path,obj):
    if path.exists():
        old=read(path)
        assert old==obj
    else:
        with path.open('x',encoding='utf-8') as f:
            json.dump(obj,f,indent=2,allow_nan=False)


def verify(files):
    for k,h in files.items():
        assert sha(ROOT/k)==h,k


def oracle(p,dt,lag):
    return Oracle(p,dt,lag,adrc='relative_degree' in p)


@lru_cache(maxsize=2200)
def impulse(m):
    # ZOH via matrix exponential, followed by the scalar Cayley-Hamilton recurrence.
    mat=np.array([[0.,1.],[-4/m,-.6/m]])
    a,b=cont2discrete((mat,np.array([[0.],[1/m]]),np.eye(2),np.zeros((2,1))),.02)[:2]
    tr=float(np.trace(a))
    det=float(np.linalg.det(a))
    h=[0.,float(b[0,0]),float((a@b)[0,0])]
    for k in range(3,600):
        h.append(tr*h[-1]-det*h[-2])
    return np.asarray(h)


@lru_cache(maxsize=1)
def matrix():
    return np.array([impulse(k/1000.)[:60] for k in range(500,1801)])


def verify_fit(log,d,f):
    n=60-d
    u=log[:n,3]
    mat=toeplitz(u,np.r_[u[0],np.zeros(n-1)])
    sse=np.square(matrix()[:,:n] @ mat.T-log[d:60,2]).sum(axis=1)
    j=int(sse.argmin())
    ix=np.where(sse<=sse[j]+.000225)[0]
    assert (f['mass'],f['low'],f['high'])==((500+j)/1000,max(500,499+int(ix[0]))/1000,min(1800,501+int(ix[-1]))/1000)
    assert abs(f['residual_mm']-math.sqrt(sse[j]/n)*1000)<1e-7


def rms(x):
    return float(np.linalg.norm(x[60:])/math.sqrt(540))


def response(u,m,d):
    z=np.convolve(u,impulse(m))[:600]
    return np.r_[np.zeros(d),z[:600-d]]


def check_recursion(log,d,dst,block):
    # Each independent recursion sees the recorded candidate measurement and applied feedback.
    ctl=oracle(PRESETS[dst],.02,d)
    maximum=0.
    for ref,(y,req,applied) in zip(log[:,1].tolist(),block.tolist()):
        reconstructed=ctl.request(ref,y)
        maximum=max(maximum,abs(req-reconstructed))
        assert min(5.,max(-5.,req))==applied
        ctl.requested=req
        ctl.commit(applied)
    assert maximum<1e-7,maximum
    return maximum


@lru_cache(maxsize=200)
def reference(path,key,method):
    q=path.with_name('result.json')
    r=read(q)
    assert r['status']=='completed' and r['input_sha256']==key and r['trace_sha256']==sha(path)
    if method!='C34':
        assert r['method']==method and r['parameters']==PRESETS[method]
    else:
        assert r['candidate_id']==34
    data=rows(path)
    assert len(data)==601
    m=read(path.with_name('config.json'))['plant']['mass_kg']
    return m,np.array([[float(v[k]) for k in ('time_s','reference','measurement','applied_input','requested_input')]
                       for v in data[:600]])


def verify_one(task):
    folder,job,paired=task
    p=folder/'predictions'/job['file']
    assert sha(p)==job['sha256']
    d=job['delay']
    with (folder/'signals'/job['signal']).open(encoding='utf-8-sig') as f:
        assert f.readline().strip()=='time_s,reference,measurement,applied_input'
        log=np.loadtxt(f,delimiter=',')
    fit=job['fit']
    verify_fit(log,d,fit)
    maxima=dict(sensor_m=0.,command_N=0.,score=0.,exact_model_m=0.)
    with np.load(p,allow_pickle=False) as file:
        assert set(file.files)==set(paired)
        for dst in file.files:
            row=paired[dst]
            key=row['input_sha256']
            m,src=reference(ROOT/row['source_trace'],key,job['source'])
            mt,tgt=reference(ROOT/row['target_trace'],key,dst)
            assert mt==m and np.array_equal(src[:,:4],log)
            assert int(row['delay'])==d
            exact=log[:,2]+response(tgt[:,3]-log[:,3],m,d)
            maxima['exact_model_m']=max(maxima['exact_model_m'],float(np.max(abs(exact-tgt[:,2]))))
            arrays=file[dst]
            assert arrays.shape==(6,600,3)
            assert np.array_equal(arrays[0,:,1:],arrays[1,:,1:])
            assert np.array_equal(arrays[0,:,0],log[:,2])
            for mode,y,m0 in zip(MODES,arrays,[None,fit['mass'],1.15,fit['mass'],fit['low'],fit['high']]):
                if mode!='oneway':
                    maxima['command_N']=max(maxima['command_N'],check_recursion(log,d,dst,y))
                if m0 is not None:
                    expected=log[:,2]+response(y[:,2]-log[:,3],m0,d)
                    err=float(np.max(abs(expected-y[:,0])))
                    maxima['sensor_m']=max(maxima['sensor_m'],err)
                errors=[abs(1000*rms(tgt[:,2]-y[:,0])-float(row[mode+'_mm'])),
                        abs(rms(tgt[:,3]-y[:,2])-float(row[mode+'_N']))]
                target_clipped=abs(tgt[60:,4]-tgt[60:,3])>1e-10
                clipped=abs(y[60:,1]-y[60:,2])>1e-10
                errors.append(abs(np.count_nonzero(target_clipped!=clipped)/540-float(row[mode+'_clip_disagree'])))
                maxima['score']=max(maxima['score'],*errors)
            assert all(abs(float(row[t])-fit[t])<1e-12 for t in fit)
            assert abs(float(row['sensitivity_mm'])-1000*max(rms(arrays[3,:,0]-v[:,0]) for v in arrays[4:]))<1e-8
            assert abs(float(row['change_N'])-rms(arrays[3,:,2]-log[:,3]))<1e-10
            assert abs(float(row['mass_width_kg'])-(fit['high']-fit['low']))<1e-10
    assert maxima['exact_model_m']<1e-8 and maxima['sensor_m']<1e-8 and maxima['score']<1e-8,maxima
    return maxima


def queues(folder,pairs):
    groups={}
    for v in pairs:
        groups.setdefault(v['route'],[]).append(v)
    records=rows(folder/'review.csv')
    for rec in records:
        g=groups[rec['route']]
        n=len(g)
        budget=n*int(rec['pct'])//100
        key=rec['score']
        order=lambda k:sorted(g,key=lambda v:(-float(v[k]),int(v['index'])))
        worst=order('fit_mm')[:n//10]
        if key=='random':
            remaining=g
            recall=budget/n
        else:
            seq=order('fit_mm' if key=='oracle' else key)
            assert [int(v[key+'_rank']) for v in seq]==list(range(1,n+1))
            remaining=seq[budget:]
            recall=sum(v in worst for v in seq[:budget])/len(worst)
        assert abs(math.fsum(float(x['fit_mm']) for x in remaining)/len(remaining)-float(rec['remaining_mean_mm']))<1e-8
        assert abs(recall-float(rec['top10_recall']))<1e-10
    assert len(records)==len(groups)*15
    return len(records)


def verify_fresh(folder):
    lock=OUT/'frozen/method.json'
    verify(read(lock)['files'])
    plan=read(folder/'plan.json')
    assert plan['frozen_sha256']==sha(lock)
    prior=read(ROOT/'outputs/preview-breadth-09/observed-after-development.json')
    assert len(prior)==5950 and len(set(plan['input_sha256']))==240 and set(prior).isdisjoint(plan['input_sha256'])
    all_runs=read(folder/'results.json')
    assert len({(v['method'],v['case_index']) for v in all_runs})==len(all_runs)==960
    for v in all_runs:
        path=OUT/v['trace_file']
        c=plan['cases'][v['case_index']]
        assert c['input_sha256']==v['input_sha256']
        assert v['parameters']==PRESETS[v['method']] and v==read(path.with_name('result.json'))
        assert c['config']==read(path.with_name('config.json'))
        data=read(path.with_name('input.json'))
        assert data['plant']==c['config']['plant'] and identity(data)==v['input_sha256']
        assert abs(c['delay']*.02-data['measurement_delay_s'])<1e-12
        assert data['reference']==[0.]*25+[.5]*576
        pulse=c['config']['disturbance']
        start=round(50*pulse['start_s'])
        end=start+round(50*pulse['pulse_width_s'])
        assert data['disturbance']==[pulse['amplitude'] if start<=k<end else 0. for k in range(601)]
    base.OUT=OUT
    base.Oracle=oracle
    verified=base.audit(folder)
    assert verified['passed'] and verified['records']==960
    return dict(runs=960,max_physics_m=verified['max_physical_error'],
                max_recursion_N=verified['max_baseline_recursion_error'],raw_sha256=sha(folder/'independent-raw-audit.json'))


def run(stage,workers):
    folder=OUT/stage
    scored=read(folder/'scored.json')
    verify(scored['files'])
    verify(read(folder/'signal-hashes.json'))
    fresh=verify_fresh(folder) if stage=='fresh' else {}
    pairs=rows(folder/'pairs.csv')
    index=read(folder/'predictions.json')
    assert index['modes']==MODES
    grouped={}
    for r in pairs:
        grouped.setdefault((int(r['index']),r['source']),{})[r['target']]=r
    assert len(pairs)==index['pairs']==(6700 if stage=='development' else 1440)
    assert sum(map(len,grouped.values()))==len(pairs)
    maxima={}
    tasks=[(folder,j,grouped[j['index'],j['source']]) for j in index['records']]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for i,m in enumerate(pool.map(verify_one,tasks,chunksize=5),1):
            for k,v in m.items():
                maxima[k]=max(maxima.get(k,0.),v)
            if i%500==0:
                print(stage,i,'/',len(tasks),flush=True)
    result=dict(passed=True,python=sys.version.split()[0],pairs=len(pairs),methods=MODES,source_logs=len(tasks),
                scores_sha256=sha(folder/'scored.json'),max_abs=maxima,review_groups=queues(folder,pairs),
                source_sha256=sha(Path(__file__)),fresh_simulation=fresh)
    emit(folder/'independent-check.json',result)
    print(result,flush=True)


if __name__=='__main__':
    if sys.version_info[:3]!=(3,9,13) or not __debug__:
        raise RuntimeError('Use the isolated Python 3.9.13 interpreter with assertions enabled')
    ap=argparse.ArgumentParser()
    ap.add_argument('stage',choices=('development','fresh'))
    ap.add_argument('--workers',type=int,default=8)
    args=ap.parse_args()
    run(args.stage,args.workers)
