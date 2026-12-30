"""Exclude impossible ongoing hypotheses after their declared maximum width."""
import numpy as np
from preview_windowed_pulse_mpc import PreviewWindowedPulseMPC
from preview_fast_pulse_mpc import prefix_dictionary
class PreviewConsistentPulseMPC(PreviewWindowedPulseMPC):
    def to_config(self):
        return dict(super().to_config(),estimator='bounded_windowed_single_pulse',expired_ongoing_hypotheses_excluded=True)
    def estimate_state(self,measurement,dt):
        if self.k>=self.delay:self.measurements.append(float(measurement))
        base=self.open[self.index].copy();sample=self.k-self.delay;window=round(self.history_window_s/dt);maximum=round(2.4/dt)
        info=dict(sample_index=self.k,estimated_amplitude=0.,estimated_onset_s=None,estimated_end_s=None,fit_gain=0.,fit_kind='none')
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
        scores=2*amps*self.dot-amps**2*norm
        # At the latest observed time an ongoing pulse cannot already exceed its maximum width.
        scores[(events>round(7.8/dt))|(events+maximum<=sample)]=-np.inf
        start=int(np.argmax(scores));amp=float(amps[start]);gain=float(scores[start]);end=None;kind='ongoing'
        def cross_at(t):
            age=t-events[ends]
            return np.where(age>=0,crosses[events[ends]-events[starts],np.maximum(age,0)],0.)
        gram=cross_at(sample)-cross_at(sample-window)
        length=np.maximum(0.,norm[starts]+norm[ends]-2*gram);dot=self.dot[starts]-self.dot[ends]
        values=np.clip(dot/(length+self.ridge*self.noise_std**2),-2.,2.)
        scores=2*values*dot-values**2*length-self.end_penalty*self.noise_std**2
        scores[events[ends]>sample]=-np.inf;best=int(np.argmax(scores))
        if scores[best]>gain:start=int(starts[best]);end=int(events[ends[best]]);amp=float(values[best]);gain=float(scores[best]);kind='ended'
        if gain<=self.start_penalty*self.noise_std**2:self.pulse_log.append(info);return np.r_[base,0.]
        onset=int(events[start]);end=end if end is not None else onset+maximum
        if self.k>=onset:base+=amp*states[self.k-onset]
        if self.k>=end:base-=amp*states[self.k-end]
        force=amp if onset<=self.k<end else 0.
        info.update(estimated_amplitude=amp,estimated_onset_s=onset*dt,estimated_end_s=end*dt,fit_gain=gain,fit_kind=kind)
        self.pulse_log.append(info);return np.r_[base,force]
