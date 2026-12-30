"""Single bounded pulse estimation from past measurements, never true load."""
from functools import lru_cache
import numpy as np
from preview_bank_mpc import PreviewBankMPC,bank_matrices

@lru_cache(maxsize=53)
def pulse_dictionary(index,dt,count):
    _,ads,bds,_,_=bank_matrices(dt,0,.5,.005);a=ads[index,:2,:2];b=bds[index,:2]
    states=np.zeros((count+1,2))
    for k in range(count):states[k+1]=a@states[k]+b
    events=np.arange(round(1.2/dt),round(10.2/dt)+1);offset=np.arange(count+1)[:,None]-events[None,:]
    design=states[np.maximum(offset,0),0];design[offset<0]=0.
    return states,events,design

class PreviewPulseMPC(PreviewBankMPC):
    def __init__(self,*args,ridge=.75,start_penalty=0.,end_penalty=2.,**kwargs):
        self.ridge=ridge;self.start_penalty=start_penalty;self.end_penalty=end_penalty;super().__init__(*args,**kwargs)
    def reset(self):
        super().reset();self.measurements=[];self.mhe_index=None;self.gram=None;self.dot=None;self.processed=-1;self.pulse_log=[]
    def to_config(self):
        return dict(super().to_config(),estimator='single_bounded_pulse_history_fit',ridge=self.ridge,start_penalty=self.start_penalty,end_penalty=self.end_penalty,
            prior_start_s=[1.2,7.8],prior_width_s=[.6,2.4],prior_amplitude=[-2.,2.],true_pulse_information=False)
    def feedback_state(self,current,measurement,dt):
        if self.k>=self.delay:self.measurements.append(float(measurement))
        base=self.open[self.index].copy();sample=self.k-self.delay
        info=dict(sample_index=self.k,estimated_amplitude=0.,estimated_onset_s=None,estimated_end_s=None,fit_gain=0.)
        if sample*dt<1.2-1e-12:
            self.pulse_log.append(info);return np.r_[base,0.]
        states,events,design=pulse_dictionary(self.index,dt,len(self.reference_values)+1)
        if self.mhe_index!=self.index:
            self.mhe_index=self.index;self.gram=np.zeros((len(events),len(events)));self.dot=np.zeros(len(events));self.processed=-1
        for j in range(self.processed+1,sample+1):
            row=design[j];residual=self.measurements[j]-self.open_outputs[j][self.index]
            self.gram+=np.outer(row,row);self.dot+=row*residual
        self.processed=sample;norm=np.diag(self.gram);valid_start=events<=round(7.8/dt)
        amp=np.clip(self.dot/(norm+self.ridge*self.noise_std**2),-2.,2.)
        score=2*amp*self.dot-amp**2*norm;score[~valid_start]=-np.inf
        start=int(np.argmax(score));amplitude=float(amp[start]);gain=float(score[start]);end=None
        difference=self.dot[:,None]-self.dot[None,:];length=np.maximum(0.,norm[:,None]+norm[None,:]-2*self.gram)
        amps=np.clip(difference/(length+self.ridge*self.noise_std**2),-2.,2.)
        ended_score=2*amps*difference-amps**2*length-self.end_penalty*self.noise_std**2
        widths=events[None,:]-events[:,None]
        mask=valid_start[:,None]&(widths>=round(.6/dt))&(widths<=round(2.4/dt))&(events[None,:]<=sample)
        ended_score[~mask]=-np.inf
        j,e=np.unravel_index(np.argmax(ended_score),ended_score.shape)
        if ended_score[j,e]>gain:start=int(j);end=int(events[e]);amplitude=float(amps[j,e]);gain=float(ended_score[j,e])
        if gain<=self.start_penalty*self.noise_std**2:
            self.pulse_log.append(info);return np.r_[base,0.]
        onset=int(events[start]);end=min(end,onset+round(2.4/dt)) if end is not None else onset+round(2.4/dt)
        age=self.k-onset;after_end=self.k-end
        if age>=0:base+=amplitude*states[age]
        if after_end>=0:base-=amplitude*states[after_end]
        disturbance=amplitude if onset<=self.k<end else 0.
        info.update(estimated_amplitude=amplitude,estimated_onset_s=onset*dt,estimated_end_s=end*dt,fit_gain=gain)
        self.pulse_log.append(info);return np.r_[base,disturbance]
