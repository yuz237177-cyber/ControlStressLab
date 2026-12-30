"""Temporary pulse-width tilt from completed negative force estimates only."""
from preview_release_mpc import PreviewReleaseMPC


class PreviewWidthWindowMPC(PreviewReleaseMPC):
    minimum_samples = 30
    confirmation_samples = 10
    confirmation_threshold = -1.25

    def __init__(self, *args, lead_delays, window_log_odds, **kwargs):
        if type(lead_delays) is not int or lead_delays not in (1, 2):
            raise ValueError("Expected one or two delay intervals")
        if window_log_odds not in (1., 0., -2., -5.):
            raise ValueError("Unregistered pulse-width tilt")
        self.lead_delays = lead_delays
        self.window_log_odds = window_log_odds
        super().__init__(*args, **kwargs)

    def reset(self):
        super().reset()
        self.width_anchor = None
        self.width_count = 0

    def _inside_window(self):
        if self.width_anchor is None or self.strong_run >= self.persistence_samples:
            return False
        age = self.k-self.width_anchor
        return (self.minimum_samples-self.lead_delays*self.delay <= age
                < self.minimum_samples+self.delay+1)

    def _record_estimate(self, force):
        if self.width_anchor is None and self.delay == 5 and self.masses[self.index] <= .8:
            self.width_count = self.width_count+1 if force <= self.confirmation_threshold else 0
            if self.width_count == self.confirmation_samples:
                self.width_anchor = self.k-self.confirmation_samples+1

    def feedback_state(self, current, measurement, dt):
        active = self._inside_window()
        original = self.light_duration_log_odds
        if active:
            self.light_duration_log_odds = self.window_log_odds
        try:
            state = super().feedback_state(current, measurement, dt)
        finally:
            self.light_duration_log_odds = original
        self.posterior_log[-1].update(width_anchor_before=self.width_anchor,
                                      width_count_before=self.width_count, width_window_active=active)
        self._record_estimate(state[2])
        return state

    def to_config(self):
        return dict(super().to_config(), lead_delays=self.lead_delays,
                    window_log_odds=self.window_log_odds, width_minimum_samples=self.minimum_samples,
                    width_threshold_N=self.confirmation_threshold, width_confirm=self.confirmation_samples,
                    width_rule='first confirmed run of past negative estimates; min width - qD through min width + D',
                    width_delay_samples=5, width_estimated_mass_max=.8)
