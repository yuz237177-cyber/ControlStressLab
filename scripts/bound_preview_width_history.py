"""Post-hoc lower bounds for a fixed executed prefix, using archived physical inputs only.

For decision k, relax future forces to the entire box [-5,5] and even let each
output sample choose its own future sequence. True m and d are offline inputs.
The scalar reachable intervals are exact for the box at each sample separately.
Summed squared distances are a lower bound, never an achievable cost claim.
"""
import csv
import math
import os
from pathlib import Path
import sys
for var in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS'):
    os.environ[var]='1'
import numpy as np
from audit_preview_tenth_second import read,rows,identity,sha,physical,dlsim

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs/preview-repair-07'


def bounds(i,path,key):
    p=read(path.with_name('input.json'))
    r=read(path.with_name('result.json'))
    assert identity(p)==key==r['input_sha256'] and sha(path)==r['trace_sha256']
    m=p['plant']['mass_kg']
    assert p['plant']['damping_N_s_m']==.6 and p['plant']['stiffness_N_m']==4
    raw=rows(path)[:-1]
    u=np.array([float(v['applied_input']) for v in raw])
    d=np.array([float(v['disturbance']) for v in raw])
    y=np.array([float(v['output']) for v in raw])
    assert len(u)==600 and max(abs(u))<=5. and np.array_equal(d,p['disturbance'][:-1])
    t=np.arange(601)*.02
    a=.3/m
    w=math.sqrt(4/m-a*a)
    step=(1.-np.exp(-a*t)*(np.cos(w*t)+a/w*np.sin(w*t)))/4.
    imp=np.diff(step)
    # Matrix entry [j,l] maps the held force on interval l to position at time j.
    lag=np.arange(600)[:,None]-np.arange(600)[None,:]-1
    G=np.where(lag>=0,imp[lag],0.)
    assert np.max(np.abs(G@(u+d)-y))<1e-11
    suffix=lambda x:np.cumsum(x[:,::-1],axis=1)[:,::-1]
    center=y[:,None]-suffix(G*u)
    radius=5*suffix(abs(G))
    distance=np.maximum(abs(center[25:]-.5)-radius[25:],0.)
    bound=2*np.sqrt(np.mean(distance**2,axis=0))
    assert np.all(np.diff(bound)>-1e-11) and abs(bound[-1]-r['nrmse'])<1e-11
    bad=np.flatnonzero(bound>.05+1e-10)
    first=int(bad[0]) if bad.size else None
    on,off=np.flatnonzero(d)[[0,-1]]
    off+=1
    assert bool(first is None)==bool(r['passed'])
    if first is not None:
        # Cross-check using the independent state-space response to one held impulse.
        sysm=physical(m,.02)
        response=dlsim(sysm,np.r_[1.,np.zeros(599)],x0=[0.,0.])[1][:,0]
        for k in [first-1,first]:
            nominal=dlsim(sysm,d+np.r_[u[:k],np.zeros(600-k)],x0=[0.,0.])[1][:,0]
            width=np.r_[np.zeros(k),5*np.cumsum(np.abs(response[:600-k]))]
            lower=math.sqrt(math.fsum(max(0.,abs(v-.5)-b)**2 for v,b in zip(nominal[25:],width[25:]))/575)*2
            assert abs(lower-bound[k])<1e-11
        assert bound[first-1]<=.05
    info=dict(index=i,mass=m,nrmse=r['nrmse'],onset_s=on*.02,release_s=off*.02,
              first_excluded_k=first,first_excluded_s=first*.02 if first is not None else None,
              previous_bound=bound[first-1] if first else None,
              first_excluded_bound=bound[first] if first else None,
              at_first_possible_load_measurement=bound[on+6],
              at_first_possible_release_measurement=bound[off+6],
              at_first_positive_limit=bound[on+np.argmax(u[on:]>5-1e-8)],
              trace=path.relative_to(ROOT).as_posix(),input_sha256=key)
    return info,[dict(index=i,k=k,time_s=k*.02,lower_nrmse=v) for k,v in enumerate(bound)]


def main():
    assert sys.version_info[:3]==(3,9,13) and __debug__
    base=read(OUT/'fresh/plan.json')['input_sha256']
    targets={r['input_sha256']:r for phase in ['fresh','challenge'] for r in read(OUT/phase/'results.json')}
    lines,full=[],[]
    for i in (268,269,274,275,280,281,286,287,293,294):
        r=targets[base[i]]
        row,data=bounds(i,OUT/r['trace_file'],base[i])
        lines.append(row)
        full+=data
        print(i,row['first_excluded_k'],row['first_excluded_s'],row['previous_bound'],row['first_excluded_bound'],
              row['at_first_possible_load_measurement'],row['at_first_positive_limit'],row['at_first_possible_release_measurement'])
    for name,group in [('history-bounds',lines),('history-bound-samples',full)]:
        with (OUT/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(group[0]))
            w.writeheader()
            w.writerows(group)


if __name__=='__main__':
    main()
