"""Retain pulse model averaging with a declared prior on pulse duration."""

import numpy as np
from scipy.special import logsumexp

from preview_fast_pulse_mpc import prefix_dictionary
from preview_onset_guard_mpc import PreviewOnsetGuardMPC
from preview_posterior_pulse_mpc import amplitude_integral


class PreviewDurationPriorMPC(PreviewOnsetGuardMPC):
    def __init__(self, *args, duration_log_odds=8., **kwargs):
        self.duration_log_odds = duration_log_odds
        super().__init__(*args, **kwargs)

    def feedback_state(self, current, measurement, dt):
        sample = self.k - self.delay
        residual_mean = 0.
        if sample >= 4:
            lo = sample - 4
            readings = [*self.measurements[lo:sample], measurement]
            prediction = [self.open_outputs[j][self.index] for j in range(lo, sample + 1)]
            residual_mean = abs(float(np.mean(np.subtract(readings, prediction))))
        position_gate = float(np.clip((residual_mean - .004) / .006, 0., 1.))
        startup = float(np.clip(1 - (sample * dt - 1.2 - self.initial_observation_s) / .30, 0., 1.))
        power = 1. + max(position_gate, startup)
        row = dict(sample_index=self.k, model_average_active=False, posterior_quiet=1., posterior_max=1.,
            posterior_entropy=0., posterior_log_evidence=0., likelihood_power_used=power,
            averaged_residual=residual_mean, initial_observation_gate=startup)
        if sample >= 0:
            self.measurements.append(float(measurement))
        nominal = self.open[self.index].copy()
        if sample < round(1.2 / dt):
            state = np.r_[nominal, 0.]
        else:
            state = self._pulse_state(sample, dt, nominal, power, row)
        self.posterior_log.append(row)
        self.move_weight = self.fixed_move_weight
        self.quiet_weight = self.fixed_move_weight
        self.active_cost = self.fixed_move_weight
        self.excursion = 0.
        self.excursion_gate = 0.
        return state

    def _pulse_state(self, sample, dt, nominal, power, row):
        states, events, design, sums, crosses, starts, ends = prefix_dictionary(
            self.index, dt, len(self.reference_values) + 1)
        if self.dot_index != self.index:
            self.dot_index = self.index
            self.dot = np.zeros(len(events))
            self.processed = -1
        window = round(self.history_window_s / dt)
        for index in range(self.processed + 1, sample + 1):
            self.dot += design[index] * (self.measurements[index] - self.open_outputs[index][self.index])
            old = index - window
            if old >= 0:
                self.dot -= design[old] * (self.measurements[old] - self.open_outputs[old][self.index])
        self.processed = sample

        def prefix(values, ages):
            return np.where(ages >= 0, values[np.maximum(ages, 0)], 0.)

        norm = prefix(sums, sample - events) - prefix(sums, sample - window - events)
        gap = events[ends] - events[starts]

        def pulse_crossproduct(index):
            age = index - events[ends]
            return np.where(age >= 0, crosses[gap, np.maximum(age, 0)], 0.)

        norm_pair = np.maximum(0., norm[starts] + norm[ends] - 2 * (
            pulse_crossproduct(sample) - pulse_crossproduct(sample - window)))
        factors, means = amplitude_integral(norm_pair, self.dot[starts] - self.dot[ends], self.noise_std**2 / power)
        prior = self.duration_log_odds * (gap * dt - .6) / 1.8
        weights = factors + prior + np.log1p(-self.no_pulse_prior) - logsumexp(prior)
        quiet_weight = np.log(self.no_pulse_prior)
        evidence = float(logsumexp(np.r_[quiet_weight, weights]))
        weights = np.exp(weights - evidence)
        quiet = float(np.exp(quiet_weight - evidence))
        contribution = weights * means
        first = self.k - events[starts]
        last = self.k - events[ends]
        start_response = np.where(first[:, None] >= 0, states[np.maximum(first, 0)], 0.)
        end_response = np.where(last[:, None] >= 0, states[np.maximum(last, 0)], 0.)
        nominal += contribution @ (start_response - end_response)
        force = float(np.sum(contribution[(first >= 0) & (last < 0)]))
        entropy = -float(np.sum(weights * np.log(np.maximum(weights, 1e-300)))) - quiet * np.log(max(quiet, 1e-300))
        row.update(model_average_active=True, posterior_quiet=quiet, posterior_max=max(float(np.max(weights)), quiet),
                   posterior_entropy=entropy, posterior_log_evidence=evidence)
        return np.r_[nominal, force]

    def command(self, reference, measurement, dt):
        raw_weight = self.first_move_l1
        fade = float(np.clip((self.k * dt - 12.70) / 1., 0., 1.))
        weight = (1. - fade) * raw_weight + fade * 1e-8
        self.first_move_l1 = weight
        try:
            action = super().command(reference, measurement, dt)
        finally:
            self.first_move_l1 = raw_weight
        self._observer_log[-1]['first_move_l1_used'] = weight
        return action

    def to_config(self):
        return dict(super().to_config(), width_prior='exponential tilt over 0.6:0.02:2.4',
                    duration_log_odds=self.duration_log_odds, move_deadband_fade_start_s=12.70,
                    move_deadband_fade_seconds=1., settled_first_move_l1=1e-8)
