"""Causal likelihood weights over quiet/positive/negative representative pulse models."""
import numpy as np
from preview_consistent_pulse_mpc import PreviewConsistentPulseMPC
from preview_fast_pulse_mpc import prefix_dictionary
GROUPS=('quiet','positive','negative')
class PreviewHypothesisMixtureMPC(PreviewConsistentPulseMPC):
    def __init__(self,*args,mixture_temperature=2.,active_hypothesis_weight=1.,**kwargs):
        if mixture_temperature<=0 or not 0<active_hypothesis_weight<=1:raise ValueError('invalid hypothesis weighting')
        self.mixture_temperature=mixture_temperature;self.active_hypothesis_weight=active_hypothesis_weight;super().__init__(*args,**kwargs)
    def to_config(self):
        return dict(super().to_config(),estimator='grouped_likelihood_bounded_pulse',mixture_estimate=True,
            mixture_temperature=self.mixture_temperature,active_hypothesis_weight=self.active_hypothesis_weight,hypothesis_force_split=.05,
            calibrated_posterior_claim=False)
    def estimate_state(self,measurement,dt):
        if self.k>=self.delay:self.measurements.append(float(measurement))
        base=self.open[self.index].copy();sample=self.k-self.delay;window=round(self.history_window_s/dt);maximum=round(2.4/dt)
        none=dict(amplitude=0.,onset=None,end=None,score=0.,kind='none')
        components=[dict(none),dict(none,score=-np.inf),dict(none,score=-np.inf)]
        states=None
        if sample*dt>=1.2-1e-12:
            states,events,design,sums,crosses,starts,ends=prefix_dictionary(self.index,dt,len(self.reference_values)+1)
            if self.mhe_index!=self.index:self.mhe_index=self.index;self.dot=np.zeros(len(events));self.processed=-1
            for j in range(self.processed+1,sample+1):
                self.dot+=design[j]*(self.measurements[j]-self.open_outputs[j][self.index])
                old=j-window
                if old>=0:self.dot-=design[old]*(self.measurements[old]-self.open_outputs[old][self.index])
            self.processed=sample
            def norm_at(t):
                age=t-events;return np.where(age>=0,sums[np.maximum(age,0)],0.)
            norm=np.maximum(0.,norm_at(sample)-norm_at(sample-window));variance=self.noise_std**2
            amps=np.clip(self.dot/(norm+self.ridge*variance),-2.,2.);scores=2*amps*self.dot-amps**2*norm
            valid=(events<=round(7.8/dt))&(events+maximum>sample)
            force=np.where((events<=self.k)&(self.k<events+maximum),amps,0.)
            masks=(abs(force)<.05,force>=.05,force<=-.05)
            for group,mask in enumerate(masks):
                allowed=valid&mask
                if allowed.any():
                    which=int(np.argmax(np.where(allowed,scores,-np.inf)));score=float(scores[which])
                    if group or score>self.start_penalty*variance:
                        components[group]=dict(amplitude=float(amps[which]),onset=int(events[which]),end=int(events[which])+maximum,score=score,kind='ongoing')
            def cross_at(t):
                age=t-events[ends]
                return np.where(age>=0,crosses[events[ends]-events[starts],np.maximum(age,0)],0.)
            length=np.maximum(0.,norm[starts]+norm[ends]-2*(cross_at(sample)-cross_at(sample-window)));dot=self.dot[starts]-self.dot[ends]
            values=np.clip(dot/(length+self.ridge*variance),-2.,2.)
            ended=2*values*dot-values**2*length-self.end_penalty*variance;ended[events[ends]>sample]=-np.inf
            best=int(np.argmax(ended))
            if ended[best]>max(components[0]['score'],self.start_penalty*variance):
                components[0]=dict(amplitude=float(values[best]),onset=int(events[starts[best]]),end=int(events[ends[best]]),score=float(ended[best]),kind='ended')
        logits=[]
        for i,c in enumerate(components):
            score=0. if c['kind']=='none' and i==0 else c['score']-self.start_penalty*self.noise_std**2
            logits.append(score/(self.mixture_temperature*self.noise_std**2)+(0. if i==0 else np.log(self.active_hypothesis_weight)))
        logits=np.array(logits);weights=np.exp(logits-max(logits));weights/=sum(weights)
        estimate=np.r_[base,0.];dominant=int(np.argmax(weights));main=components[dominant]
        info=dict(sample_index=self.k,estimated_amplitude=main['amplitude'],estimated_onset_s=None if main['onset'] is None else main['onset']*dt,
            estimated_end_s=None if main['end'] is None else main['end']*dt,fit_kind=main['kind'],fit_gain=max(0.,max(c['score'] for c in components)))
        for name,c,w in zip(GROUPS,components,weights):
            if c['onset'] is not None:
                onset,end,amp=c['onset'],c['end'],c['amplitude'];delta=np.zeros(2)
                if self.k>=onset:delta+=amp*states[self.k-onset]
                if self.k>=end:delta-=amp*states[self.k-end]
                estimate[:2]+=w*delta
                if onset<=self.k<end:estimate[2]+=w*amp
            info.update({name+'_weight':float(w),name+'_amplitude':c['amplitude'],name+'_onset_s':None if c['onset'] is None else c['onset']*dt,
                name+'_end_s':None if c['end'] is None else c['end']*dt,name+'_score':float(c['score']) if np.isfinite(c['score']) else None,name+'_kind':c['kind']})
        self.pulse_log.append(info);return estimate
