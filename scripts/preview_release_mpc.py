"""Research-only: respond to weak load evidence and retire a preview reserve."""
import numpy as np

from preview_onset_reserve_mpc import PreviewOnsetReserveMPC


class PreviewReleaseMPC(PreviewOnsetReserveMPC):
    def __init__(self, *args, early_response, cancel_reserve, plateau_m, **kwargs):
        if not all(type(v) is bool for v in (early_response, cancel_reserve)):
            raise ValueError("Expected boolean switches")
        if plateau_m not in (0., .014, .020):
            raise ValueError("Unregistered plateau")
        self.early_response = early_response
        self.cancel_reserve = cancel_reserve
        self.plateau_m = plateau_m
        super().__init__(*args, **kwargs)

    def reset(self):
        super().reset()
        self.eligible = self.withdrawn = self.prompt = False
        self.negative_run = 0

    def feedback_state(self, current, measurement, dt):
        state = super().feedback_state(current, measurement, dt)
        self._update_reserve(state[2], self.posterior_log[-1]['posterior_quiet'])
        return state

    def _update_reserve(self, force, quiet):
        self.eligible = bool(self.reserve_active and self.delay == 5 and self.masses[self.index] <= .8)
        self.negative_run = min(10, self.negative_run+1) if force <= -.75 else 0
        if self.eligible and self.cancel_reserve and self.negative_run == 10:
            self.withdrawn = True
        deadline = round((self.latest_onset_s + 2*self.reserve_half_span_s)/self.dt)
        self.prompt = bool(self.eligible and self.early_response and not self.withdrawn
                           and self.k <= deadline and self._confirmation < 10
                           and not (self._confirmation == 9 and abs(force) >= .75)
                           and force <= -.10 and quiet >= .25)

    def _extra(self, positions):
        if not self.eligible:
            return super()._extra(positions)
        if self.withdrawn:
            return np.zeros_like(positions, dtype=float)
        if self.plateau_m:
            h = self.reserve_half_span_s
            t = positions*self.dt - self.latest_onset_s
            distance = np.maximum(-2*h-t, t-h)
            extra = self.plateau_m*.5*(1.+np.cos(np.pi*np.clip(distance/(2*h), 0., 1.)))
        else:
            extra = super()._extra(positions)
        return extra + (.060 if self.prompt else 0.)

    def command(self, reference, measurement, dt):
        action = super().command(reference, measurement, dt)
        self._observer_log[-1].update(release_eligible=self.eligible, negative_run=self.negative_run,
                                    withdrawn=self.withdrawn, early_prompt=self.prompt)
        return action

    def to_config(self):
        return dict(super().to_config(), early_response=self.early_response,
                    cancel_reserve=self.cancel_reserve, plateau_m=self.plateau_m,
                    release_delay_samples=5, release_max_estimated_mass=.8,
                    early_force_threshold=-.10, early_min_quiet=.25, early_increment_m=.060,
                    withdrawal_samples=10, withdrawal_force=-.75,
                    release_profile="Optional plateau from T-2h to T+h, current update before QP")
