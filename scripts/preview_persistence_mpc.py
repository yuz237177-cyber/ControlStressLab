"""Use sustained *past* disturbance estimates to adapt a light model's duration prior."""

from math import isfinite

from preview_repair_mpc import PreviewRepairMPC


class PreviewPersistenceMPC(PreviewRepairMPC):
    """Light models initially allow short pulses. A sustained estimate shifts the prior."""

    def __init__(self, *args, persistence_samples=45, persistence_force=1.,
                 persistent_duration_log_odds=8., **kwargs):
        if (type(persistence_samples) is not int or persistence_samples <= 0
                or not 0 < persistence_force <= 2. or not isfinite(persistent_duration_log_odds)):
            raise ValueError('Invalid evidence threshold or duration prior')
        self.persistence_samples = persistence_samples
        self.persistence_force = persistence_force
        self.persistent_duration_log_odds = persistent_duration_log_odds
        super().__init__(*args, **kwargs)

    def reset(self):
        super().reset()
        self.strong_run = 0

    def feedback_state(self, current, measurement, dt):
        previous = self.strong_run
        initial = self.light_duration_log_odds
        if previous == self.persistence_samples:
            self.light_duration_log_odds = self.persistent_duration_log_odds
        try:
            state = super().feedback_state(current, measurement, dt)
        finally:
            self.light_duration_log_odds = initial
        self.posterior_log[-1]['strong_run_before'] = previous
        # The experiment admits one pulse. Retain the prior, never lock the force.
        if previous < self.persistence_samples:
            self.strong_run = previous + 1 if abs(state[2]) >= self.persistence_force else 0
        return state

    def to_config(self):
        return dict(super().to_config(), persistence_samples=self.persistence_samples,
                    persistence_force=self.persistence_force,
                    persistent_duration_log_odds=self.persistent_duration_log_odds,
                    prior_condition='consecutive past absolute force estimates, latched until reset')
