"""Evaluate only sealed forecasts. Selection scores never use the target trajectory."""
import argparse
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from statistics import fmean
from lab_io import ROOT, OUT, CORE, EXTRA, check, sha, rows, save_csv, read, write, require_frozen
from log_replay import START, STEPS, MODES, rms
import numpy as np

MAIN=MODES[:4]
KEYS=['sensitivity_mm','mass_width_kg','change_N','random','oracle']


def describe(g):
    x=np.array([r['fit_mm'] for r in g])
    out=dict(n=len(g))
    for key in MAIN:
        y=np.array([r[key+'_mm'] for r in g])
        out.update({key+'_median':float(np.median(y)),key+'_mean':float(y.mean()),
                    key+'_p90':float(np.quantile(y,.90)),key+'_max':float(y.max()),
                    key+'_force_mean':fmean(r[key+'_N'] for r in g),
                    key+'_clip_disagree':fmean(r[key+'_clip_disagree'] for r in g),
                    key+'_fit_better':int((x<y).sum()),key+'_fit_worse':int((x>y).sum())})
    return out


def review(g):
    """Preserve input-index tie-breaking. Each route is a separate review queue."""
    n=len(g)
    assert n in (240,670)
    actual=sorted(g,key=lambda r:(-r['fit_mm'],r['index']))
    worst={r['index'] for r in actual[:n//10]}
    result=[]
    for score in KEYS:
        order=actual if score=='oracle' else (None if score=='random' else
                    sorted(g,key=lambda r:(-r[score],r['index'])))
        if order:
            for i,r in enumerate(order,1):
                r[score+'_rank']=i
        for pct in (10,20,40):
            budget=n*pct//100
            left=g if not order else order[budget:]
            recall=budget/n if not order else len(worst & {r['index'] for r in order[:budget]})/len(worst)
            result.append(dict(route=g[0]['route'],block=g[0]['block'],score=score,n=n,pct=pct,
                               reviewed=budget,remaining_mean_mm=fmean(v['fit_mm'] for v in left),top10_recall=recall))
    return result


def compare(pred, truth):
    assert pred.shape==(6,STEPS,3) and truth.shape==(STEPS,3)
    out={}
    for key,values in zip(MODES,pred):
        y,request,applied=values[START:].T
        ty,trequest,tapplied=truth[START:].T
        out[key+'_mm']=1000*rms(y-ty)
        out[key+'_N']=rms(applied-tapplied)
        out[key+'_clip_disagree']=float(np.mean((abs(request-applied)>1e-10)!=(abs(trequest-tapplied)>1e-10)))
    return out


def evaluate(stage):
    d=OUT/stage
    lock=require_frozen() if stage=='fresh' else None
    index=read(d/'predictions.json')
    assert index['frozen_sha256']==lock and index['modes']==list(MODES)
    assert index['signal_index_sha256']==sha(d/'signal-hashes.json')
    check(read(d/'signal-hashes.json'))
    if (d/'scored.json').exists():
        check(read(d/'scored.json')['files'])
        print('Already scored',stage)
        return
    registry={(int(r['index']),r['source']):r for r in rows(d/'truth-index.csv')}

    @lru_cache(maxsize=3500)
    def truth(i,m):
        meta=registry[i,m]
        path=ROOT/meta['path']
        assert sha(path)==meta['trace_sha256']
        r=rows(path)
        assert len(r)==STEPS+1
        return np.array([[float(x[c]) for c in ('measurement','requested_input','applied_input')] for x in r[:-1]])

    data=[]
    for job in index['records']:
        i,src=job['index'],job['source']
        path=d/'predictions'/job['file']
        assert sha(path)==job['sha256']
        meta=registry[i,src]
        with np.load(path,allow_pickle=False) as file:
            assert sorted(file.files)==sorted(job['scores'])
            for dst,scores in job['scores'].items():
                assert meta['key']==registry[i,dst]['key']
                block='core' if (src,dst) in CORE else 'extension'
                assert block=='core' or (src,dst) in EXTRA
                row=dict(index=i,source=src,target=dst,route=src+'__'+dst,block=block,delay=job['delay'],
                         input_sha256=meta['key'],source_trace=meta['path'],target_trace=registry[i,dst]['path'],
                         prediction=job['file'],**job['fit'],**scores)
                row.update(compare(file[dst],truth(i,dst)))
                data.append(row)
    assert len(data)==len({(v['input_sha256'],v['route']) for v in data})==index['pairs']
    data.sort(key=lambda v:(v['route'],v['index']))
    queues=defaultdict(list)
    for v in data:
        queues[v['route']].append(v)
    assert len(queues)==(6 if stage=='fresh' else 10)
    allocation=[q for g in queues.values() for q in review(g)]
    macro=[]
    groups=[]
    for name in ('core','extension'):
        g=[v for v in data if v['block']==name]
        if not g:
            continue
        groups.append(dict(block=name,by='all',value=name,**describe(g)))
        for key in ('route','target','source','delay'):
            groups.extend(dict(block=name,by=key,value=x,**describe([v for v in g if v[key]==x]))
                          for x in sorted({v[key] for v in g}))
        for score in KEYS:
            for pct in (10,20,40):
                selected=[v for v in allocation if v['block']==name and v['pct']==pct and v['score']==score]
                macro.append(dict(block=name,pct=pct,score=score,
                            remaining_mean_mm=fmean(v['remaining_mean_mm'] for v in selected),
                            top10_recall=fmean(v['top10_recall'] for v in selected)))
    files=[]
    for name,g in [('pairs',data),('review',allocation),('budget',macro),('subgroups',groups),
                   ('worse-than-nominal',[v for v in data if v['fit_mm']>v['nominal_mm']])]:
        target=d/(name+'.csv')
        if g:
            save_csv(target,g)
        else:
            target.write_text(','.join(data[0])+'\n',encoding='utf-8-sig')
        files.append(target)
    from lab_io import manifest
    write(d/'scored.json',dict(files=manifest(files+[d/'predictions.json',d/'signal-hashes.json',Path(__file__)]),
          summary=[v for v in groups if v['by']=='all'],budget20=[v for v in macro if v['pct']==20]),immutable=True)
    core=groups[0]
    print(stage,{k:round(v,5) for k,v in core.items() if k.endswith(('_mean','_median'))})
    print([(v['score'],round(v['remaining_mean_mm'],4),round(v['top10_recall'],4))
           for v in macro if v['pct']==20 and v['block']=='core'])


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('stage',choices=('development','fresh'))
    evaluate(parser.parse_args().stage)
