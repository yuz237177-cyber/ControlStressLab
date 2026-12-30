"""Offline matched-condition falsification test. No access to plant truth or trial labels."""
import numpy as np

Q=np.linspace(.5,1.8,521)
WIDTH=np.repeat([10,30,90],[54,18,6])
START=np.concatenate([np.arange(60,600,w) for w in [10,30,90]])
LIMIT=4*.005*np.sqrt(2/WIDTH)+1e-9
GAIN=1/np.sqrt(Q*.6**2/4-.6**4/64)
MARGIN=np.diff(Q)**2/4*GAIN[:-1]*GAIN[1:]/np.sqrt(2*.6*4)


def impulse_bank():
    m=Q[:,None]
    t=np.arange(600)*.02
    decay=.3/m
    w=np.sqrt(4/m-decay**2)
    step=(1-np.exp(-decay*t)*(np.cos(w*t)+decay/w*np.sin(w*t)))/4
    return np.diff(step,axis=1,prepend=0.)


BANK=impulse_bank()


def decide(residual,energy):
    """Intersect all affine strips for one common interpolation weight per segment."""
    tol=LIMIT+energy*MARGIN[:,None]
    a=residual[:-1]
    delta=np.diff(residual,axis=0)
    flat=delta==0
    safe=np.where(flat,1,delta)
    first=(-tol-a)/safe
    last=(tol-a)/safe
    low=np.maximum(0,np.where(flat,0,np.minimum(first,last)).max(axis=1))
    high=np.minimum(1,np.where(flat,1,np.maximum(first,last)).min(axis=1))
    valid=(low<=high)&~(flat&(np.abs(a)>tol)).any(axis=1)
    ratios=(np.abs(residual)/LIMIT).max(axis=1)
    return dict(conflict=int(not valid.any()),possible_segments=int(valid.sum()),
                nominal_conflict=int(ratios[260]>1),grid_conflict=int(ratios.min()>1),
                best_grid_ratio=float(ratios.min()),margin_max_mm=float(1000*energy*MARGIN.max()))


def assess(src,trial,delay):
    assert src.shape==trial.shape==(600,4) and delay in range(6)
    assert np.isfinite(src).all() and np.isfinite(trial).all()
    assert np.array_equal(src[:,:2],trial[:,:2]) and np.allclose(src[:,0],np.arange(600)/50)
    assert max(np.max(np.abs(r[:,3])) for r in (src,trial))<=5+1e-10
    dy,u=(trial[:,2:]-src[:,2:]).T
    avg=np.r_[0,np.cumsum(dy)]
    measured=(avg[START+WIDTH]-avg[START])/WIDTH
    # Average the shifted inputs before convolution, to form only the 78 block responses.
    offsets=START[:,None]-delay-np.arange(600)
    accum=np.r_[0,np.cumsum(u)]
    reg=(accum[(offsets+WIDTH[:,None]).clip(min=0)]-accum[offsets.clip(min=0)])/WIDTH[:,None]
    residual=measured-BANK@reg.T
    assert np.isfinite(residual).all()
    return decide(residual,float(np.sqrt(.02*np.dot(u,u))))
