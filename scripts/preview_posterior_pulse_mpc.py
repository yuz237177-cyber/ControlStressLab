"""Windowed finite pulse model averaging with integrated bounded amplitude."""
import numpy as np
from scipy.special import log_ndtr,logsumexp
from preview_bank_mpc import PreviewBankMPC
from preview_fast_pulse_mpc import prefix_dictionary

def amplitude_integral(norm,dot,variance):
    """Log Bayes factor and mean for N(0,4) amplitude truncated to [-2,2]."""
    precision=norm+variance/4.;mean=dot/precision;sd=np.sqrt(variance/precision)
    a=(-2.-mean)/sd;b=(2.-mean)/sd
    # Work in the appropriate Gaussian tail, avoiding cancellation at positive bounds.
    upper=np.where(a>=0,log_ndtr(-a),log_ndtr(b));lower=np.where(a>=0,log_ndtr(-b),log_ndtr(a))
    log_probability=upper+np.log(-np.expm1(np.minimum(lower-upper,0.)))
    log_prior_probability=float(log_ndtr(1.)+np.log1p(-np.exp(log_ndtr(-1.)-log_ndtr(1.))))
    log_factor=.5*dot*dot/(variance*precision)-.5*np.log1p(4*norm/variance)+log_probability-log_prior_probability
    correction=np.exp(-.5*a*a-.5*np.log(2*np.pi)-log_probability)-np.exp(-.5*b*b-.5*np.log(2*np.pi)-log_probability)
    posterior_mean=np.clip(mean+sd*correction,-2.,2.)
    return log_factor,posterior_mean

class PreviewPosteriorPulseMPC(PreviewBankMPC):
    def __init__(self,*args,history_window_s=2.4,no_pulse_prior=.5,**kwargs):
        if history_window_s<=0 or not 0<no_pulse_prior<1:raise ValueError('invalid model averaging configuration')
        self.history_window_s=history_window_s;self.no_pulse_prior=no_pulse_prior;super().__init__(*args,**kwargs)
    def reset(self):
        super().reset();self.measurements=[];self.dot=None;self.processed=-1;self.dot_index=-1;self.posterior_log=[]
    def to_config(self):
        return dict(super().to_config(),estimator='finite_pulse_amplitude_integrated_model_average',history_window_s=self.history_window_s,
            no_pulse_prior=self.no_pulse_prior,amplitude_prior='N(0,4) truncated [-2,2]',onset_prior='uniform 1.2:0.02:7.8',
            width_prior='uniform 0.6:0.02:2.4',all_legal_pulse_pairs=True,estimated_mass_conditioning=True,
            window_weights_are_not_calibrated_real_world_probabilities=True,external_reference_unchanged=True)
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
        projection=self.dot[starts]-self.dot[ends]
        logz,means=amplitude_integral(lengths,projection,self.noise_std**2)
        logweights=logz+np.log1p(-self.no_pulse_prior)-np.log(len(starts));logquiet=np.log(self.no_pulse_prior)
        evidence=float(logsumexp(np.r_[logquiet,logweights]));weights=np.exp(logweights-evidence);quiet=float(np.exp(logquiet-evidence))
        assert np.isfinite(weights).all() and np.isfinite(means).all()
        contribution=weights*means
        first=np.where((self.k>=events[starts])[:,None],states[np.maximum(self.k-events[starts],0)],0.)
        last=np.where((self.k>=events[ends])[:,None],states[np.maximum(self.k-events[ends],0)],0.)
        base+=contribution@(first-last)
        force=float(sum(contribution*((self.k>=events[starts])&(self.k<events[ends]))))
        entropy=-float(sum(weights*np.log(np.maximum(weights,1e-300))))-quiet*np.log(max(quiet,1e-300))
        info.update(model_average_active=True,posterior_quiet=quiet,posterior_max=max(float(max(weights)),quiet),posterior_entropy=entropy,posterior_log_evidence=evidence)
        self.posterior_log.append(info);return np.r_[base,force]
    def command(self,reference,measurement,dt):
        u=super().command(reference,measurement,dt);self._observer_log[-1].update(self.posterior_log[-1]);return u
