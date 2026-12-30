"""Post-hoc accounting. Uses two sensor/action logs, never the true mass or the load."""
from functools import lru_cache
from statistics import fmean
import numpy as np
from scipy.signal import cont2discrete

from lab_io import OUT, check, read, rows, save_csv, sha, write
from log_replay import START, rms


@lru_cache(maxsize=1500)
def kernel(m,d):
    a,b=cont2discrete((np.array([[0.,1.],[-4/m,-.6/m]]),np.array([[0.],[1/m]]),
                       np.eye(2),np.zeros((2,1))),.02)[:2]
    vector=b[:,0]
    h=np.zeros(600)
    for k in range(1+d,len(h)):
        h[k]=vector[0]
        vector=a @ vector
    return h


def decompose(source,target,estimate,mass,delay):
    """Candidate prediction error = measured-path discrepancy + applied-feedback change."""
    def propagate(u):
        return np.convolve(kernel(mass,delay),u)[:600]
    direct=source[:,2]+propagate(target[:,3]-source[:,3])-target[:,2]
    feedback=propagate(estimate[:,2]-target[:,3])
    total=estimate[:,0]-target[:,2]
    remaining=float(np.max(np.abs(total-direct-feedback)))
    assert remaining<1e-8
    return tuple(a*1000. for a in (direct,feedback,total)),remaining


def run(stage):
    d=OUT/stage
    check(read(d/'scored.json')['files'])
    check(read(d/'signal-hashes.json'))
    assert read(d/'independent-check.json')['passed']
    records=rows(d/'pairs.csv')
    @lru_cache(maxsize=3500)
    def get(name,i):
        return np.loadtxt(d/'signals'/f'{name}-{i:03}.csv',delimiter=',',skiprows=1)
    results=[]
    for r in records:
        i=int(r['index'])
        with np.load(d/'predictions'/r['prediction'],allow_pickle=False) as data:
            block=data[r['target']][3]
        (direct,feedback,total),rem=decompose(get(r['source'],i),get(r['target'],i),
                                   block,float(r['mass']),int(r['delay']))
        q,b,e=[v[START:] for v in (direct,feedback,total)]
        x,y,t=map(rms,(q,b,e))
        assert abs(t-float(r['fit_mm']))<1e-8
        cross=2*float(np.mean(q*b))
        assert abs(x*x+y*y+cross-t*t)<1e-5
        effect='amplified' if t-x>1e-6 else 'attenuated' if x-t>1e-6 else 'tie'
        row=dict(index=i,route=r['route'],block=r['block'],input_sha256=r['input_sha256'],
            model_mm=x,feedback_mm=y,total_mm=t,cross_mm2=cross,net_mm=t-x,effect=effect,
            max_identity_error_m=rem,review_rank=int(r['sensitivity_mm_rank']))
        results.append(row)
    save_csv(d/'diagnosis.csv',results)
    out=[]
    for label in ['core','extension']+sorted({v['route'] for v in results}):
        g=[r for r in results if label in (r['route'],r['block'])]
        if not g:
            continue
        out.append(dict(group=label,n=len(g),model_mean_mm=fmean(v['model_mm'] for v in g),
                   feedback_mean_mm=fmean(v['feedback_mm'] for v in g),total_mean_mm=fmean(v['total_mm'] for v in g),
                   amplified=sum(v['effect']=='amplified' for v in g),attenuated=sum(v['effect']=='attenuated' for v in g),
                   cancellation=sum(v['cross_mm2']<0 for v in g),max_identity_error_m=max(v['max_identity_error_m'] for v in g)))
    save_csv(d/'diagnosis-groups.csv',out)
    print(stage,out[0],flush=True)


if __name__=='__main__':
    for s in ('fresh','development'):
        run(s)
