"""Independent replay of all six test batches and repetition scores, Python 3.9 only."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import math
import sys
from independent import ROOT,OUT,base,read,sha,identity,rows,verify,oracle,PRESETS,emit,np

DEST=ROOT/'outputs/log-replay-noise-02'
FIRST=OUT/'fresh'
BATCHES=[f'repeat-{k+1}' for k in range(6)]


def one(stage):
    folder=DEST/stage
    r=BATCHES.index(stage)
    old=read(FIRST/'plan.json')['cases']
    plan=read(folder/'plan.json')
    assert plan['registration']==sha(DEST/'registration.json')
    assert plan['controllers']==PRESETS
    records=read(folder/'results.json')
    assert len(records)==960 and len({(j['case_index'],j['method']) for j in records})==960
    base.OUT=DEST
    base.Oracle=oracle
    for item in records:
        path=DEST/item['trace_file']
        i=item['case_index']
        c=read(path.with_name('config.json'))
        payload=read(path.with_name('input.json'))
        assert read(path.with_name('result.json'))==item
        assert c==plan['cases'][i]['config'] and item['parameters']==PRESETS[item['method']]
        assert payload['plant']==c['plant'] and payload['measurement_delay_s']==c['conditions']['measurement_delay_s']
        assert item['input_sha256']==identity(payload)==plan['input_sha256'][i]
        assert c['conditions']['seed']==372001+r*1000+i
        c['conditions']['seed']=old[i]['config']['conditions']['seed']
        assert c==old[i]['config']
        pulse=c['disturbance']
        t=round(50*pulse['start_s'])
        end=t+round(50*pulse['pulse_width_s'])
        assert payload['disturbance']==[pulse['amplitude'] if t<=k<end else 0. for k in range(601)]
        assert payload['reference']==[0.]*25+[.5]*576
    result=base.audit(folder)
    assert result['passed'] and result['records']==960
    return dict(runs=960,physics_m=result['max_physical_error'],command_N=result['max_baseline_recursion_error'],
                sha256=sha(folder/'independent-raw-audit.json'))


def check_chunk(inputs):
    lookup={(s,v['case_index'],v['method']):v for s in BATCHES for v in read(DEST/s/'results.json')}
    original={(int(v['index']),v['route']):v for v in rows(FIRST/'pairs.csv')}
    saved=[v for v in rows(DEST/'scores.csv') if int(v['index']) in inputs]
    maxdiff=0.
    for i in inputs:
        actual={}
        for name in PRESETS:
            sequences=[]
            for s in BATCHES:
                rec=lookup[s,i,name]
                path=DEST/rec['trace_file']
                assert sha(path)==rec['trace_sha256']
                seq=np.loadtxt(path,delimiter=',',skiprows=61,usecols=(3,5),max_rows=540)
                sequences.append(seq*np.array([1000.,1.]))
            actual[name]=np.array(sequences)
        for row in [v for v in saved if int(v['index'])==i]:
            source=original[i,row['route']]
            assert row['source_input']==source['input_sha256'] and row['rank']==source['sensitivity_mm_rank']
            name=source['target']
            with np.load(FIRST/'predictions'/source['prediction'],allow_pickle=False) as archive:
                pred=archive[name][3,60:][:,[0,2]]*np.array([1000.,1.])
            values=actual[name]-pred
            for j,field in enumerate(('sensor','action')):
                # Independent identity for two or more replicates: average squared mean minus variance / n.
                def calc(v):
                    n=v.shape[0]
                    mean=np.mean(v,axis=0)
                    variance=np.sum((v-mean)**2,axis=0)/(n-1)
                    return float(np.dot(mean,mean)/540-variance.mean()/n)
                v=values[:,:,j]
                raw=float(np.linalg.norm(v[:2])**2/1080.)
                adj=calc(v[:2])
                ref=calc(v[2:])
                for key,target in [('raw',raw),('corrected',adj),('reference',ref),('noise',raw-adj),
                                  ('raw_gap',abs(raw-ref)),('corrected_gap',abs(adj-ref))]:
                    observed=float(row[field+'_'+key])
                    maxdiff=max(maxdiff,abs(target-observed))
                    assert math.isclose(target,observed,abs_tol=1e-7,rel_tol=1e-9)
    return len(saved),maxdiff


def run():
    registration=read(DEST/'registration.json')
    verify(registration['files'])
    verify(read(OUT/'frozen/method.json')['files'])
    assert registration['first_lock']==sha(OUT/'frozen/method.json')
    old=read(OUT/'observed-after-replay.json')
    new={h for k in BATCHES for h in read(DEST/k/'plan.json')['input_sha256']}
    assert len(new)==1440 and new.isdisjoint(old)
    assert set(read(DEST/'observed-after-repeats.json'))==new.union(old)
    with ProcessPoolExecutor(max_workers=6) as pool:
        raw=dict(zip(BATCHES,pool.map(one,BATCHES)))
        print('verified simulations',sum(x['runs'] for x in raw.values()),flush=True)
        chunks=list(pool.map(check_chunk,[list(range(i,240,6)) for i in range(6)]))
    assert sum(x for x,_ in chunks)==1440
    scores=rows(DEST/'scores.csv')
    assert len({(x['index'],x['route']) for x in scores})==1440
    summaries=[read(DEST/'summary.json')]+rows(DEST/'routes.csv')
    for s in summaries:
        group=scores if 'route' not in s else [v for v in scores if v['route']==s['route']]
        for prefix in ('sensor','action'):
            for k in ('raw','noise','corrected','reference','raw_gap','corrected_gap'):
                key=prefix+'_'+k
                assert abs(float(s[key])-math.fsum(float(r[key]) for r in group)/len(group))<1e-7
            assert sum(float(v[prefix+'_corrected'])<0 for v in group)==int(s[prefix+'_negative'])
        for name,cut in [('random',0),('sensitivity',48)]:
            seq=[math.sqrt(float(x['sensor_raw'])) for x in group if int(x['rank'])>cut]
            assert abs(math.fsum(seq)/len(seq)-float(s[name+'_remaining_rms_mm']))<1e-10
    result=dict(passed=True,records=5760,scored=1440,python=sys.version.split()[0],batches=raw,
           max_score_difference=max(y for _,y in chunks),files={name:sha(DEST/name) for name in
           ('scores.csv','routes.csv','summary.json','registration.json','observed-after-repeats.json')})
    emit(DEST/'independent-check.json',result)
    print('all scores verified',result['max_score_difference'])


if __name__=='__main__':
    if sys.version_info[:3]!=(3,9,13) or not __debug__:
        raise RuntimeError('Use independent Python 3.9.13 with assertions')
    run()
