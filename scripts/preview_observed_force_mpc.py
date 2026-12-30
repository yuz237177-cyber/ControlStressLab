"""Predict across the measurement gap without presuming an unseen pulse end."""

import numpy as np

from preview_onset_guard_mpc import PreviewOnsetGuardMPC


class PreviewObservedForceMPC(PreviewOnsetGuardMPC):
    def to_config(self):
        return dict(super().to_config(), delay_force_prediction='hold_last_observed_force',
                    latest_possible_force_end_s=10.2)

    def feedback_state(self, current, measurement, dt):
        actual_index = self.k
        delay = self.delay
        if actual_index < delay:
            return super().feedback_state(current, measurement, dt)

        # The parent builds a posterior from the measurements arriving now. Ask it
        # to summarize the pulse at the observed time, keeping the current nominal
        # state so the disturbance contribution can be propagated separately.
        observed_index = actual_index - delay
        self.k, self.delay = observed_index, 0
        try:
            estimated = super().feedback_state(current, measurement, dt)
        finally:
            self.k, self.delay = actual_index, delay
        nominal = self.open[self.index]
        correction = estimated[:2] - nominal
        force = float(estimated[2])
        step = self.ads[self.index, :2, :2]
        gain = self.bds[self.index, :2]
        last_possible_end = round(10.2 / dt)
        for index in range(observed_index, actual_index):
            correction = step @ correction + gain * (force if index < last_possible_end else 0.)
        if actual_index >= last_possible_end:
            force = 0.
        self.posterior_log[-1]['sample_index'] = actual_index
        return np.r_[nominal + correction, force]
