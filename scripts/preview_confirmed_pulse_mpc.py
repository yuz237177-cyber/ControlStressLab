"""Keep a confirmed pulse until arrived measurements support its end."""

import numpy as np

from preview_fast_pulse_mpc import prefix_dictionary
from preview_onset_guard_mpc import PreviewOnsetGuardMPC


class PreviewConfirmedPulseMPC(PreviewOnsetGuardMPC):
    def __init__(self, *args, end_evidence_threshold=.009, **kwargs):
        self.end_evidence_threshold = end_evidence_threshold
        super().__init__(*args, **kwargs)

    def reset(self):
        super().reset()
        self.anchor = None
        self.confirmation_count = 0
        self.confirmation_sign = 0.

    def feedback_state(self, current, measurement, dt):
        state = super().feedback_state(current, measurement, dt)
        sample = self.k - self.delay
        row = self.posterior_log[-1]
        row.update(pulse_anchor_start=None, pulse_anchor_amplitude=None, pulse_end_evidence=0.)
        if sample < round(1.2 / dt):
            return state
        states, events, design, norms, *_ = prefix_dictionary(self.index, dt, len(self.reference_values) + 1)
        if self.anchor is None:
            sign = float(np.sign(state[2]))
            if abs(state[2]) >= 1.25:
                self.confirmation_count = self.confirmation_count + 1 if sign == self.confirmation_sign else 1
                self.confirmation_sign = sign
            else:
                self.confirmation_count = 0
            if self.confirmation_count < 4:
                return state
            ages = sample - events
            norm = norms[np.maximum(0, ages)]
            estimates = np.clip(self.dot / (norm + .25 * self.noise_std**2), -2., 2.)
            scores = 2 * estimates * self.dot - estimates**2 * norm
            valid = (ages >= 4) & (ages < round(2.4 / dt)) & (events <= round(7.8 / dt))
            valid &= np.sign(estimates) == sign
            which = int(np.argmax(np.where(valid, scores, -np.inf)))
            if not valid[which] or abs(estimates[which]) < 1.25:
                return state
            self.anchor = (int(events[which]), float(estimates[which]))
        onset, amplitude = self.anchor
        end = onset + round(2.4 / dt)
        comparison = []
        for index in range(sample - 4, sample + 1):
            predicted = self.open_outputs[index][self.index] + amplitude * states[max(index - onset, 0), 0]
            comparison.append(self.measurements[index] - predicted)
        end_evidence = -float(np.sign(amplitude)) * float(np.mean(comparison))
        row['pulse_end_evidence'] = end_evidence
        if sample >= end or (sample >= onset + round(.6 / dt) and end_evidence > self.end_evidence_threshold):
            self.anchor = None
            self.confirmation_count = 0
            return state
        correction = amplitude * states[self.k - onset]
        if self.k >= end:
            correction -= amplitude * states[self.k - end]
        row.update(pulse_anchor_start=onset, pulse_anchor_amplitude=amplitude)
        force = amplitude if self.k < end else 0.
        return np.r_[self.open[self.index] + correction, force]

    def command(self, reference, measurement, dt):
        nominal = self.first_move_l1
        fade = float(np.clip((self.k * dt - 12.70) / 1.0, 0., 1.))
        weight = (1. - fade) * nominal + fade * 1e-8
        self.first_move_l1 = weight
        try:
            command = super().command(reference, measurement, dt)
        finally:
            self.first_move_l1 = nominal
        self._observer_log[-1]['first_move_l1_used'] = weight
        return command

    def to_config(self):
        return dict(super().to_config(), pulse_end_confirmation=True,
                    end_evidence_threshold=self.end_evidence_threshold,
                    move_deadband_fade_start_s=12.70, move_deadband_fade_seconds=1.,
                    settled_first_move_l1=1e-8)
