"""Delay-scaled, bounded reference reserve near the last admissible pulse onset."""

import numpy as np

from preview_persistence_mpc import PreviewPersistenceMPC


class PreviewOnsetReserveMPC(PreviewPersistenceMPC):
    """Use only the known onset support and already arrived estimates.

    The support boundary is part of the single-pulse model, not the onset of the
    current case. A no-load trial receives exactly the same treatment.
    """
    latest_onset_s = 7.8
    reserve_half_span_s = .32
    reserve_confirmation_samples = 10
    reserve_confirmation_force = .75

    def __init__(self, *args, reserve_peak_m, **kwargs):
        if not 0 <= reserve_peak_m <= .03:
            raise ValueError("Invalid reserve peak")
        self.reserve_peak_m = reserve_peak_m
        super().__init__(*args, **kwargs)
        if self.dt != .02 or self.horizon != 80:
            raise ValueError("Reference reserve study uses the frozen 20 ms / 80 step horizon")
        self.reserve_decision_sample = round((self.latest_onset_s - self.reserve_half_span_s)/self.dt) - self.horizon

    def reset(self):
        super().reset()
        self.reserve_active = False
        self._confirmation = 0

    def _extra(self, positions):
        span = self.reserve_half_span_s
        z = np.clip(abs(positions*self.dt - (self.latest_onset_s + span))/(2*span), 0., 1.)
        return self.reserve_peak_m * (self.delay*self.dt/.1)**2 * .5 * (1. + np.cos(np.pi*z))

    def reference_targets(self, positions, dt):
        base = super().reference_targets(positions, dt)
        return base + self._extra(positions) if self.reserve_active else base

    def command(self, reference, measurement, dt):
        confirmed = self._confirmation == self.reserve_confirmation_samples
        if self.k == self.reserve_decision_sample:
            self.reserve_active = not confirmed
        action = super().command(reference, measurement, dt)
        row = self._observer_log[-1]
        extra = float(self._extra(self.k)) if self.reserve_active else 0.
        row.update(reserve_active=self.reserve_active, reserve_confirmed_before=confirmed,
                   reserve_extra_m=extra, effective_target=row['internal_target']+extra)
        if not confirmed:
            self._confirmation = (self._confirmation+1 if
                                  abs(row['estimated_disturbance']) >= self.reserve_confirmation_force else 0)
        return action

    def to_config(self):
        return dict(super().to_config(), reserve_peak_m=self.reserve_peak_m,
                    latest_onset_s=self.latest_onset_s, reserve_half_span_s=self.reserve_half_span_s,
                    reserve_confirmation_samples=self.reserve_confirmation_samples,
                    reserve_confirmation_force=self.reserve_confirmation_force,
                    reserve_decision_sample=self.reserve_decision_sample,
                    reserve_profile='raised cosine, peak at latest onset + span, radius 2 spans',
                    reserve_delay_scale_s=.1, reserve_delay_power=2, effective_target_includes_reserve=True)
