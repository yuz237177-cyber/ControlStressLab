"""Preserve prompt disturbance response at the start of the declared onset range."""

import numpy as np

from preview_fixed_first_move_mpc import PreviewFixedFirstMoveMPC


class PreviewOnsetGuardMPC(PreviewFixedFirstMoveMPC):
    def __init__(self, *args, initial_observation_s=.6, **kwargs):
        if initial_observation_s <= 0:
            raise ValueError('Initial observation interval must be positive')
        self.initial_observation_s = initial_observation_s
        super().__init__(*args, likelihood_power=2., **kwargs)

    def feedback_state(self, current, measurement, dt):
        observed_index = self.k - self.delay
        mean_residual = 0.
        if observed_index >= 4:
            lo = observed_index - 4
            readings = [*self.measurements[lo:observed_index], measurement]
            model = [self.open_outputs[j][self.index] for j in range(lo, observed_index + 1)]
            mean_residual = abs(float(np.mean(np.subtract(readings, model))))
        evidence = float(np.clip((mean_residual - .004) / .006, 0., 1.))
        transition_start = 1.2 + self.initial_observation_s
        startup = float(np.clip(1 - (observed_index * dt - transition_start) / .30, 0., 1.))
        power = 1 + max(evidence, startup)
        self.likelihood_power = power
        try:
            state = super().feedback_state(current, measurement, dt)
        finally:
            self.likelihood_power = 2.
        self.posterior_log[-1].update(likelihood_power_used=power, averaged_residual=mean_residual,
                                      initial_observation_gate=startup)
        return state

    def to_config(self):
        config = super().to_config()
        config.pop('working_likelihood_variance')
        return dict(config, likelihood_schedule='position_with_initial_onset_interval',
                    quiet_power=1., evidence_scale=.006, initial_observation_s=self.initial_observation_s,
                    onset_range_start_s=1.2, initial_observation_fade_s=.30)
