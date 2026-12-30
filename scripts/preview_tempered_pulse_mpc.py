"""Likelihood-power sensitivity for pulse averaging; physical noise is unchanged."""
import numpy as np
from scipy.special import logsumexp
from preview_posterior_pulse_mpc import PreviewPosteriorPulseMPC,amplitude_integral
from preview_fast_pulse_mpc import prefix_dictionary
class PreviewTemperedPulseMPC(PreviewPosteriorPulseMPC):
    def __init__(self,*args,likelihood_power=2.,**kwargs):
        if not 1<=likelihood_power<=8:raise ValueError('invalid declared likelihood power')
        self.likelihood_power=likelihood_power;super().__init__(*args,**kwargs)
    def to_config(self):
        return dict(super().to_config(),likelihood_power=self.likelihood_power,
            working_likelihood_variance=self.noise_std**2/self.likelihood_power,physical_noise_unchanged=True,
            posterior_weights_calibrated=False,numerical_reduction='numpy sum/max')
    def feedback_state(self,current,measurement,dt):
        if self.k>=self.delay:self.measurements.append(float(measurement))
        sample=self.k-self.delay;info=dict(sample_index=self.k,model_average_active=False,posterior_quiet=1.,posterior_max=1.,posterior_entropy=0.,posterior_log_evidence=0.)
        base=self.open[self.index].copy()
        if sample*dt<1.2-1e-12:self.posterior_log.append(info);return np.r_[base,0.]
        states,events,design,sums,crosses,starts,ends=prefix_dictionary(self.index,dt,len(self.reference_values)+1)
        if self.dot_index!=self.index:self.dot_index=self.index;self.dot=np.zeros(len(events));self.processed=-1
        window=round(self.history_window_s/dt)
        for j in range(self.processed+1,sample+1):
            self.dot+=design[j]*(self.measurements[j]-self.open_outputs[j][self.index]);old=j-window
            if old>=0:self.dot-=design[old]*(self.measurements[old]-self.open_outputs[old][self.index])
        self.processed=sample
        def norm_at(t):
            age=t-events;return np.where(age>=0,sums[np.maximum(age,0)],0.)
        norm=np.maximum(0.,norm_at(sample)-norm_at(sample-window))
        def cross_at(t):
            age=t-events[ends];return np.where(age>=0,crosses[events[ends]-events[starts],np.maximum(age,0)],0.)
        lengths=np.maximum(0.,norm[starts]+norm[ends]-2*(cross_at(sample)-cross_at(sample-window)))
        logz,means=amplitude_integral(lengths,self.dot[starts]-self.dot[ends],self.noise_std**2/self.likelihood_power)
        lw=logz+np.log1p(-self.no_pulse_prior)-np.log(len(starts));evidence=float(logsumexp(np.r_[np.log(self.no_pulse_prior),lw]))
        weights=np.exp(lw-evidence);quiet=float(np.exp(np.log(self.no_pulse_prior)-evidence));contribution=weights*means
        assert np.isfinite(weights).all() and np.isfinite(means).all()
        first=np.where((self.k>=events[starts])[:,None],states[np.maximum(self.k-events[starts],0)],0.)
        last=np.where((self.k>=events[ends])[:,None],states[np.maximum(self.k-events[ends],0)],0.)
        base+=contribution@(first-last);force=float(np.sum(contribution*((self.k>=events[starts])&(self.k<events[ends]))))
        entropy=-float(np.sum(weights*np.log(np.maximum(weights,1e-300))))-quiet*np.log(max(quiet,1e-300))
        info.update(model_average_active=True,posterior_quiet=quiet,posterior_max=max(float(np.max(weights)),quiet),posterior_entropy=entropy,posterior_log_evidence=evidence)
        self.posterior_log.append(info);return np.r_[base,force]
