"""Repeat prospective physical cases with independent receiver noise. No refitting."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from itertools import combinations
from pathlib import Path
from statistics import fmean
from unittest.mock import patch
from lab_io import ROOT,OUT,NAMES,params,read,write,rows,save_csv,manifest,sha,check,now,require_frozen
import holdout
from holdout import study,digest,input_payload
import numpy as np

DEST=ROOT/'outputs/log-replay-noise-02'
FRESH=OUT/'fresh'
BATCHES=tuple(f'repeat-{r+1}' for r in range(6))
FIELDS=('sensor','action')


def register():
    previous=read(OUT/'observed-after-replay.json')
    assert len(previous)==6190
    lock=require_frozen()
    audit=read(FRESH/'independent-check.json')
    assert audit['passed'] and audit['scores_sha256']==sha(FRESH/'scored.json')
    check(read(FRESH/'scored.json')['files'])
    files=manifest([Path(__file__),ROOT/'innovation/noise_audit.py',ROOT/'docs/LOG_REPLAY_NOISE_02_PROTOCOL.md',
                    OUT/'observed-after-replay.json',FRESH/'plan.json',FRESH/'independent-check.json',
                    FRESH/'pairs.csv',FRESH/'predictions.json'])
    config=dict(first_lock=lock,files=files,runs=5760,prior=len(previous))
    if not (DEST/'registration.json').exists():
        write(DEST/'registration.json',dict(created=now(),**config),immutable=True)
    saved=read(DEST/'registration.json')
    saved.pop('created')
    assert config==saved
    return previous


def run_one(job):
    with patch.object(holdout,'OUT',DEST):
        return holdout.single(job)


def simulate(workers):
    previous=register()
    src=read(FRESH/'plan.json')['cases']
    controls=params()
    versions=read(DEST/'registration.json')['files']
    for r,stage in enumerate(BATCHES):
        cases=deepcopy(src)
        folder=DEST/stage
        for i,v in enumerate(cases):
            c=v['config']
            c['conditions']['seed']=372001+r*1000+i
            v['family']='noise_replication'
            v['input_sha256']=digest(input_payload(c))
            assert v['input_sha256'] not in previous
            previous[v['input_sha256']]='log-replay-noise-02/'+stage
        write(folder/'plan.json',dict(registration=sha(DEST/'registration.json'),cases=cases,expected_runs=960,
                  input_sha256=[x['input_sha256'] for x in cases],controllers=controls),immutable=True)
    assert len(previous)==7630
    write(DEST/'observed-after-repeats.json',previous,immutable=True)
    print('Registered',sha(DEST/'registration.json'),'1440 new noise traces',flush=True)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for stage in BATCHES:
            folder=DEST/stage
            cases=read(folder/'plan.json')['cases']
            jobs=study.jobs_for(folder,cases,[(k,j+1,controls[k]) for j,k in enumerate(NAMES)])
            data=[]
            for row in pool.map(run_one,jobs,chunksize=4):
                assert row['status']=='completed'
                assert row['input_sha256']==cases[row['case_index']]['input_sha256']
                data.append(row)
            check(versions)
            write(folder/'results.json',data,immutable=True)
            print(stage,len(data),flush=True)


def raw(record):
    p=DEST/record['trace_file']
    assert sha(p)==record['trace_sha256']
    values=rows(p)
    assert len(values)==601
    return np.array([[float(v['measurement'])*1000,float(v['applied_input'])] for v in values[60:600]])


def estimate(p,y):
    e=p[None,:,:]-y
    noise=np.mean((y[0]-y[1])**2,axis=0)/2
    unadjusted=np.mean(e[:2]**2,axis=(0,1))
    corrected=np.mean(e[0]*e[1],axis=0)
    assert np.allclose(unadjusted-noise,corrected,atol=1e-7,rtol=1e-10)
    reference=np.mean([e[i]*e[j] for i,j in combinations(range(2,6),2)],axis=(0,1))
    result={}
    quantities=dict(raw=unadjusted,noise=noise,corrected=corrected,reference=reference,
                    raw_gap=abs(unadjusted-reference),corrected_gap=abs(corrected-reference))
    for i,name in enumerate(FIELDS):
        for k,v in quantities.items():
            result[name+'_'+k]=float(v[i])
    return result


def summarize(items):
    out=dict(n=len(items))
    for field in FIELDS:
        for k in ('raw','noise','corrected','reference','raw_gap','corrected_gap'):
            key=field+'_'+k
            out[key]=fmean(v[key] for v in items)
        out[field+'_negative']=sum(v[field+'_corrected']<0 for v in items)
        for k in ('raw','corrected'):
            out[field+'_'+k+'_aggregate_gap']=abs(out[field+'_'+k]-out[field+'_reference'])
    for label,g in [('random',items),('sensitivity',[v for v in items if v['rank']>48])]:
        out[label+'_remaining_rms_mm']=fmean(v['sensor_raw']**.5 for v in g)
    return out


def score():
    register()
    predictions=read(FRESH/'predictions.json')['records']
    index={r['file']:r['sha256'] for r in predictions}
    pairs=rows(FRESH/'pairs.csv')
    records={(stage,r['case_index'],r['method']):r for stage in BATCHES for r in read(DEST/stage/'results.json')}
    assert len(records)==5760
    result=[]
    for i in range(240):
        candidates={method:np.stack([raw(records[s,i,method]) for s in BATCHES]) for method in NAMES}
        for r in [v for v in pairs if int(v['index'])==i]:
            path=FRESH/'predictions'/r['prediction']
            assert sha(path)==index[r['prediction']]
            with np.load(path,allow_pickle=False) as f:
                pred=f[r['target']][3,60:600][:,[0,2]]*np.array([1000.,1.])
            score=estimate(pred,candidates[r['target']])
            result.append(dict(index=i,route=r['route'],rank=int(r['sensitivity_mm_rank']),
                 source_input=r['input_sha256'],paired_rms_mm=float(r['fit_mm']),**score))
    assert len(result)==1440
    result.sort(key=lambda r:(r['route'],r['index']))
    save_csv(DEST/'scores.csv',result)
    groups=[dict(route=route,**summarize([v for v in result if v['route']==route]))
            for route in sorted({v['route'] for v in result})]
    save_csv(DEST/'routes.csv',groups)
    summary=summarize(result)
    summary['directions_closer']=sum(v['sensor_corrected_aggregate_gap']<v['sensor_raw_aggregate_gap'] for v in groups)
    write(DEST/'summary.json',summary,immutable=True)
    print(summary,flush=True)


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=('simulate','score'))
    parser.add_argument('--workers',type=int,default=12)
    args=parser.parse_args()
    if args.action=='simulate':
        simulate(args.workers)
    else:
        score()
