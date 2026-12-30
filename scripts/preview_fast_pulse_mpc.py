"""Same history-fit pulse model, using exact prefix cross products."""
from functools import lru_cache
import numpy as np
from preview_pulse_mpc import PreviewPulseMPC, pulse_dictionary

@lru_cache(maxsize=53)
def prefix_dictionary(index, dt, count):
    states, events, design = pulse_dictionary(index, dt, count)
    step = states[:, 0]
    norm_prefix = np.cumsum(step * step)
    maximum = round(2.4 / dt)
    cross_prefix = np.zeros((maximum + 1, len(step)))
    for gap in range(maximum + 1):
        cross_prefix[gap, :len(step)-gap] = np.cumsum(step[gap:] * step[:len(step)-gap])
    starts, ends = np.nonzero((events[:, None] <= round(7.8 / dt)) &
        (events[None, :] - events[:, None] >= round(.6 / dt)) &
        (events[None, :] - events[:, None] <= maximum))
    return states, events, design, norm_prefix, cross_prefix, starts, ends

class PreviewFastPulseMPC(PreviewPulseMPC):
    def to_config(self):
        return dict(super().to_config(), estimator_arithmetic='prefix_cross_products')

    def feedback_state(self, current, measurement, dt):
        if self.k >= self.delay:
            self.measurements.append(float(measurement))
        base = self.open[self.index].copy(); sample = self.k-self.delay
        info = dict(sample_index=self.k, estimated_amplitude=0., estimated_onset_s=None,
                    estimated_end_s=None, fit_gain=0.)
        if sample*dt < 1.2-1e-12:
            self.pulse_log.append(info); return np.r_[base, 0.]
        states, events, design, sums, crosses, starts, ends = prefix_dictionary(
            self.index, dt, len(self.reference_values)+1)
        if self.mhe_index != self.index:
            self.mhe_index = self.index; self.dot = np.zeros(len(events)); self.processed = -1
        for j in range(self.processed+1, sample+1):
            self.dot += design[j] * (self.measurements[j]-self.open_outputs[j][self.index])
        self.processed = sample
        ages = sample-events
        norm = np.where(ages >= 0, sums[np.maximum(ages, 0)], 0.)
        amplitude = np.clip(self.dot/(norm+self.ridge*self.noise_std**2), -2., 2.)
        score = 2*amplitude*self.dot-amplitude**2*norm
        score[events > round(7.8/dt)] = -np.inf
        start = int(np.argmax(score)); amp = float(amplitude[start]); gain = float(score[start]); end = None
        elapsed = sample-events[ends]
        gram = np.where(elapsed >= 0,
            crosses[events[ends]-events[starts], np.maximum(elapsed, 0)], 0.)
        length = np.maximum(0., norm[starts]+norm[ends]-2*gram)
        dot = self.dot[starts]-self.dot[ends]
        amplitudes = np.clip(dot/(length+self.ridge*self.noise_std**2), -2., 2.)
        ended = 2*amplitudes*dot-amplitudes**2*length-self.end_penalty*self.noise_std**2
        ended[elapsed < 0] = -np.inf
        best = int(np.argmax(ended))
        if ended[best] > gain:
            start = int(starts[best]); end = int(events[ends[best]])
            amp = float(amplitudes[best]); gain = float(ended[best])
        if gain <= self.start_penalty*self.noise_std**2:
            self.pulse_log.append(info); return np.r_[base, 0.]
        onset = int(events[start]); end = min(end, onset+round(2.4/dt)) if end is not None else onset+round(2.4/dt)
        if self.k >= onset: base += amp*states[self.k-onset]
        if self.k >= end: base -= amp*states[self.k-end]
        disturbance = amp if onset <= self.k < end else 0.
        info.update(estimated_amplitude=amp, estimated_onset_s=onset*dt,
                    estimated_end_s=end*dt, fit_gain=gain)
        self.pulse_log.append(info)
        return np.r_[base, disturbance]
