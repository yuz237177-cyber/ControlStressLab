"""Windowed causal pulse fit, retaining physical pulse responses and all cost guards."""
import numpy as np
from preview_asymmetric_cost_mpc import PreviewAsymmetricCostMPC
from preview_fast_pulse_mpc import prefix_dictionary
class PreviewWindowedPulseMPC(PreviewAsymmetricCostMPC):
    def __init__(self,*args,history_window_s=2.4,**kwargs):
        if not .4<=history_window_s<=8.:raise ValueError('invalid history window')
        self.history_window_s=history_window_s;super().__init__(*args,**kwargs)
    def to_config(self):
        return dict(super().to_config(),estimator='windowed_single_bounded_pulse',history_window_s=self.history_window_s)
    def estimate_state(self,measurement,dt):
        if self.k>=self.delay:self.measurements.append(float(measurement))
        base=self.open[self.index].copy();sample=self.k-self.delay;window=round(self.history_window_s/dt)
        info=dict(sample_index=self.k,estimated_amplitude=0.,estimated_onset_s=None,estimated_end_s=None,fit_gain=0.)
        if sample*dt<1.2-1e-12:self.pulse_log.append(info);return np.r_[base,0.]
        states,events,design,sums,crosses,starts,ends=prefix_dictionary(self.index,dt,len(self.reference_values)+1)
        if self.mhe_index!=self.index:self.mhe_index=self.index;self.dot=np.zeros(len(events));self.processed=-1
        for j in range(self.processed+1,sample+1):
            self.dot+=design[j]*(self.measurements[j]-self.open_outputs[j][self.index])
            old=j-window
            if old>=0:self.dot-=design[old]*(self.measurements[old]-self.open_outputs[old][self.index])
        self.processed=sample
        def norm_at(t):
            age=t-events;return np.where(age>=0,sums[np.maximum(age,0)],0.)
        norm=np.maximum(0.,norm_at(sample)-norm_at(sample-window))
        amps=np.clip(self.dot/(norm+self.ridge*self.noise_std**2),-2.,2.)
        scores=2*amps*self.dot-amps**2*norm;scores[events>round(7.8/dt)]=-np.inf
        start=int(np.argmax(scores));amp=float(amps[start]);gain=float(scores[start]);end=None
        def cross_at(t):
            age=t-events[ends]
            return np.where(age>=0,crosses[events[ends]-events[starts],np.maximum(age,0)],0.)
        gram=cross_at(sample)-cross_at(sample-window)
        length=np.maximum(0.,norm[starts]+norm[ends]-2*gram);dot=self.dot[starts]-self.dot[ends]
        values=np.clip(dot/(length+self.ridge*self.noise_std**2),-2.,2.)
        scores=2*values*dot-values**2*length-self.end_penalty*self.noise_std**2
        scores[events[ends]>sample]=-np.inf;best=int(np.argmax(scores))
        if scores[best]>gain:start=int(starts[best]);end=int(events[ends[best]]);amp=float(values[best]);gain=float(scores[best])
        if gain<=self.start_penalty*self.noise_std**2:self.pulse_log.append(info);return np.r_[base,0.]
        onset=int(events[start]);end=min(end,onset+round(2.4/dt)) if end is not None else onset+round(2.4/dt)
        if self.k>=onset:base+=amp*states[self.k-onset]
        if self.k>=end:base-=amp*states[self.k-end]
        force=amp if onset<=self.k<end else 0.
        info.update(estimated_amplitude=amp,estimated_onset_s=onset*dt,estimated_end_s=end*dt,fit_gain=gain)
        self.pulse_log.append(info);return np.r_[base,force]
    def feedback_state(self,current,measurement,dt):
        state=self.estimate_state(measurement,dt)
        factor=float(np.clip((float(self.masses[self.index])-.5)/1.3,0.,1.))
        self.quiet_weight=self.quiet_low+(self.quiet_high-self.quiet_low)*factor
        gain=max(0.,self.pulse_log[-1]['fit_gain']);threshold=self.evidence_threshold*self.noise_std**2
        self.confidence=float(np.clip((abs(state[2])-.25)/.75,0.,1.))*max(0.,gain-threshold)/(gain+threshold)
        sign=float(np.clip((state[2]+.25)/.5,0.,1.))
        self.effective_active_weight=self.active_weight+(self.positive_active_weight-self.active_weight)*sign
        self.move_weight=(1-self.confidence)*self.quiet_weight+self.confidence*self.effective_active_weight
        return state
