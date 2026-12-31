"""Paired-log diagnosis. The only inputs are two four-column logs and the declared lag."""
from functools import lru_cache
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'innovation'))
from compatibility import assess,BANK
import numpy as np

CLASSES=('normal','bias','delay','load','friction')
T=np.arange(5,595)
ONSETS=np.repeat(np.arange(60,391,5),19)
WIDTHS=np.tile(np.arange(30,121,5),67)
START=(T[None,:]-ONSETS[:,None]).clip(min=0)
END=(T[None,:]-ONSETS[:,None]-WIDTHS[:,None]).clip(min=0)
WINDOW=slice(5,595)


@lru_cache(maxsize=1)
def spectra():
    return np.fft.rfft(BANK,n=1200)


def solve(yb,anchor,d,j):
    g=BANK[j]
    errors=np.array([yb[T+q]-anchor for q in range(6)])
    r=errors[d]
    cost=np.einsum('ij,ij->i',errors,errors)
    null=float(cost[d])
    cost[d]=np.inf
    lag=int(cost.argmin())
    offset=float(np.clip(r.mean(),-.03,.03))
    # Unknown input pulse. Every template is the difference of two delayed step responses.
    step=np.cumsum(g)
    patterns=step[START]-step[END]
    norm=np.einsum('ij,ij->i',patterns,patterns)
    dot=patterns@r
    forces=(dot/norm).clip(-4,4)
    p=int((forces*(2*dot-forces*norm)).argmax())
    force=float(forces[p])
    # The measured interval velocity uses only the available target record.
    h=np.convolve(np.diff(yb[d:d+595])/.02,g)[WINDOW]
    damping=float(np.clip(-(h@r)/(h@h),0,.6)) if h@h else 0.
    sse=np.array([null,np.sum((r-offset)**2),cost[lag],
                  np.sum((r-force*patterns[p])**2),np.sum((r+damping*h)**2)])
    assert np.isfinite(sse).all()
    best=1+int(sse[1:].argmin())
    gain=float(np.sqrt(max(0,null-sse[best])/.00005))
    fits=dict(offset_mm=offset*1000,lag_fit=lag,delta_force_N=force,
              onset_fit=int(ONSETS[p]),width_fit=int(WIDTHS[p]),extra_damping=damping)
    return sse,CLASSES[best],gain,fits


def classify(source,target,declared):
    if not 0<=declared<=5 or source.shape!=target.shape or source.shape!=(600,4):
        raise ValueError('Expected two 600-sample logs and a common lag in 0..5')
    gate=assess(source,target,declared)['conflict']
    du=target[:,3]-source[:,3]
    response=np.fft.irfft(spectra()*np.fft.rfft(du,1200),n=1200)[:,WINDOW]
    ya=source[T+declared,2]
    yb=target[:,2]
    j=int(np.sum((response-(yb[T+declared]-ya))**2,axis=1).argmin())
    sse,winner,gain,fits=solve(yb,ya+response[j],declared,j)
    _,fixed,fixed_gain,_=solve(yb,ya+response[260],declared,260)
    scores={k+'_mm':float(np.sqrt(cost/len(T))*1000) for k,cost in zip(CLASSES,sse)}
    return dict(gate=gate,mass=(200+j)/400,**scores,gain=gain,
                gated=winner if gate else 'normal',profile=winner if gain>5 else 'normal',
                nominal=fixed if fixed_gain>5 else 'normal',nominal_gain=fixed_gain,**fits)
