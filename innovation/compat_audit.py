"""Independent verification under Python 3.9. No project modules or classification code."""
from concurrent.futures import ProcessPoolExecutor
import math
import random
import sys
from independent import ROOT,OUT,base,read,sha,identity,rows,verify,oracle,PRESETS,emit,np,impulse

DEST=ROOT/'outputs/log-compatibility-03'
GROUPS=('source','match','shift02','shift10','shift50')
INJECT=(0,0,.02,.1,.5)


def raw(stage):
    b=GROUPS.index(stage)
    folder=DEST/stage
    plan=read(folder/'plan.json')
    assert plan['registration']==sha(DEST/'registration.json') and plan['controllers']==PRESETS
    result=read(folder/'results.json')
    assert len(result)==len(plan['cases'])==240
    base.OUT=DEST
    base.Oracle=oracle
    rng=random.Random(381101)
    for i,r in enumerate(result):
        path=DEST/r['trace_file']
        assert i==r['case_index'] and r['method']==('PI' if b else 'PID_aw')
        assert r==read(path.with_name('result.json')) and r['parameters']==PRESETS[r['method']]
        payload=read(path.with_name('input.json'))
        assert identity(payload)==r['input_sha256']==plan['input_sha256'][i]
        c=read(path.with_name('config.json'))
        assert c==plan['cases'][i]['config'] and payload['plant']==c['plant']
        m=.5+1.3*((i//10)%4+rng.random())/4
        j=i//2%5
        amp=rng.uniform(*[(-2,-1),(-1,-.15),None,(.15,1),(1,2)][j]) if j!=2 else 0.
        s,n=rng.randint(60,390),rng.randint(30,120)
        amp+=INJECT[b]*(1 if amp<0 or (not amp and i%2==0) else -1)
        assert payload['reference']==[0.]*25+[.5]*576
        assert payload['disturbance']==[0.]*s+[amp]*n+[0.]*(601-s-n)
        assert payload['measurement_delay_s']==.02*(i//40)
        assert c['conditions']['seed']==(383001 if b else 382001)+i
        assert c['conditions']['noise_std']==.005
        assert c['plant']['mass_kg']==m
        assert c['plant']['stiffness_N_m']==4 and c['plant']['damping_N_s_m']==.6
    audit=base.audit(folder)
    assert audit['passed'] and audit['records']==240
    return dict(runs=240,physics_m=audit['max_physical_error'],command_N=audit['max_baseline_recursion_error'],
                sha256=sha(folder/'independent-raw-audit.json'))


def check_chunk(chunk):
    truth={s:read(DEST/s/'results.json') for s in GROUPS}
    plan=read(DEST/'source/plan.json')['cases']
    records=rows(DEST/'pairs.csv')
    grid=np.arange(200,721)/400.
    freq=np.fft.rfft(np.array([impulse(m) for m in grid]),1200)
    nerr=0.
    boundratio=0.
    for row in records:
        i=int(row['index'])
        if i%8!=chunk:
            continue
        d=i//40
        assert int(row['delay'])==d
        xy=[]
        for g,j in [('source','source'),(row['stage'],'target')]:
            file=DEST/truth[g][i]['trace_file']
            log=np.loadtxt(file,delimiter=',',skiprows=1,max_rows=600,usecols=(0,1,3,5))
            saved=np.loadtxt(DEST/'signals'/row[j],delimiter=',',skiprows=1)
            assert np.array_equal(saved,log)
            xy.append(log[:,2:])
        y,u=(xy[1]-xy[0]).T
        values=np.fft.irfft(freq*np.fft.rfft(u,1200),1200)[:,:600]
        tmp=y[60:]-values[:,60-d:600-d]
        # Test the deterministic envelope at the known physical mass in the auditor only.
        m=plan[i]['config']['plant']['mass_kg']
        j=min(int(m*400)-200,519)
        w=m*400-200-j
        interp=(1-w)*values[j]+w*values[j+1]
        error=float(np.max(np.abs(np.convolve(u,impulse(m))[:600]-interp)))
        factor=(.6**2/4)*(grid-.6**2/16)
        bound=(.0025/2)**2*np.linalg.norm(u)*math.sqrt(.02/(4.8))/np.sqrt(factor[:-1]*factor[1:])
        assert error<=bound[j]+1e-9
        boundratio=max(boundratio,error/(bound[j]+1e-9))
        # Scan strips sequentially. No grid masses or fitted parameters from the classifier.
        lower=np.zeros(520)
        upper=np.ones(520)
        peak=np.zeros(521)
        for width in (90,30,10):
            tol=.005*math.sqrt(2/width)*4+1e-9
            for start in range(0,540,width):
                means=tmp[:,start:start+width].mean(axis=1)
                peak=np.maximum(peak,np.abs(means)/tol)
                for sign in (-1,1):
                    a=sign*np.diff(means)
                    b=tol+bound-sign*means[:-1]
                    pos=a>0
                    neg=a<0
                    lower[(a==0)&(b<0)]=2
                    upper[pos]=np.minimum(upper[pos],b[pos]/a[pos])
                    lower[neg]=np.maximum(lower[neg],b[neg]/a[neg])
        count=np.count_nonzero(lower<=upper)
        assert int(row['possible_segments'])==count and int(row['conflict'])==int(count==0)
        assert int(row['nominal_conflict'])==int(peak[260]>1) and int(row['grid_conflict'])==int(min(peak)>1)
        assert int(row['incorrect'])==int((count==0)==(row['stage']=='match'))
        assert float(row['shift_N'])==INJECT[GROUPS.index(row['stage'])]
        nerr=max(nerr,abs(min(peak)-float(row['best_grid_ratio'])))
        assert abs(max(bound)*1000-float(row['margin_max_mm']))<1e-8
    assert nerr<1e-7
    return nerr,boundratio


def run():
    reg=read(DEST/'registration.json')
    verify(reg['files'])
    verify(read(OUT/'frozen/method.json')['files'])
    assert reg['first_lock']==sha(OUT/'frozen/method.json')
    old=read(ROOT/'outputs/log-replay-noise-02/observed-after-repeats.json')
    new={h for s in GROUPS for h in read(DEST/s/'plan.json')['input_sha256']}
    assert len(old)==7630 and len(new)==1200 and new.isdisjoint(old)
    assert set(read(DEST/'observed-after-compatibility.json'))==new.union(old)
    verify(read(DEST/'signal-hashes.json'))
    study=read(DEST/'decisions.json')
    assert study['registration']==sha(DEST/'registration.json') and study['inputs']==sha(DEST/'signal-hashes.json')
    assert study['sealed']>reg['created']
    result=read(DEST/'summary.json')
    assert result['decisions']==sha(DEST/'decisions.json')
    records=rows(DEST/'pairs.csv')
    sealed={(v['source'],v['target']):v for v in study['decisions']}
    assert len(records)==len(study['decisions'])==len(sealed)==960
    assert len({(int(v['index']),v['stage']) for v in records})==960
    assert result['errors']==[{k:type(result['errors'][0][k])(v) for k,v in r.items()}
                              for r in records if int(r['incorrect'])]
    for r in records:
        assert all(str(v)==r[k] for k,v in sealed[r['source'],r['target']].items())
    for group,summary in zip(result['groups'],rows(DEST/'groups.csv')):
        assert all(str(v)==summary[k] for k,v in group.items())
        g=[v for v in records if v['stage']==group['stage']]
        assert len(g)==group['n']==240
        for k in ('conflict','grid_conflict','nominal_conflict','incorrect'):
            assert sum(int(v[k]) for v in g)==group[k]
    with ProcessPoolExecutor(max_workers=8) as pool:
        batches=dict(zip(GROUPS,pool.map(raw,GROUPS)))
        print('verified 1200 simulations',flush=True)
        checks=list(pool.map(check_chunk,range(8)))
    files={k:sha(DEST/k) for k in ('registration.json','signal-hashes.json','decisions.json','summary.json',
                                 'pairs.csv','groups.csv','observed-after-compatibility.json')}
    audit=dict(passed=True,records=1200,pairs=960,batches=batches,python=sys.version.split()[0],
               max_ratio_diff=max(v[0] for v in checks),max_interp_fraction=max(v[1] for v in checks),files=files)
    emit(DEST/'independent-check.json',audit)
    print('verified 960 decisions',audit['max_ratio_diff'],audit['max_interp_fraction'])


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    run()
