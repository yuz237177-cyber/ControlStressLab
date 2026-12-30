"""Research variant of frozen R4, with separable startup and pulse-prior changes."""

from math import isfinite

from preview_duration_prior_mpc import PreviewDurationPriorMPC


class PreviewRepairMPC(PreviewDurationPriorMPC):
    """Keep R4 as the identity setting. Use only the model bank's mass estimate."""

    def __init__(self, *args, startup_move_weight=None, light_duration_log_odds=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.startup_move_weight = self.fixed_move_weight if startup_move_weight is None else startup_move_weight
        self.light_duration_log_odds = (self.duration_log_odds if light_duration_log_odds is None
                                        else light_duration_log_odds)
        if not (isfinite(self.startup_move_weight) and self.startup_move_weight > 0
                and isfinite(self.light_duration_log_odds)):
            raise ValueError('Invalid startup cost or light-model prior')

    def feedback_state(self, current, measurement, dt):
        # The bank has already incorporated the current delayed sample.
        original = self.duration_log_odds
        if self.masses[self.index] <= .8:
            self.duration_log_odds = self.light_duration_log_odds
        try:
            state = super().feedback_state(current, measurement, dt)
            self.posterior_log[-1]['duration_log_odds_used'] = self.duration_log_odds
        finally:
            self.duration_log_odds = original
        if self.k * dt < 1.2 - 1e-12:
            self.move_weight = self.quiet_weight = self.active_cost = self.startup_move_weight
        return state

    def to_config(self):
        return dict(super().to_config(), startup_move_weight=self.startup_move_weight,
                    startup_move_end_s=1.2, light_duration_log_odds=self.light_duration_log_odds,
                    light_mass_estimate_max_kg=.8, action_cost='startup_L2_then_fixed_plus_first_move_L1')
