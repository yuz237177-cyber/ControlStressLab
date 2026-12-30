"""Use position and slope evidence for online pulse-likelihood sharpening."""

import numpy as np

from preview_evidence_tempered_mpc import PreviewEvidenceTemperedMPC
from preview_tempered_pulse_mpc import PreviewTemperedPulseMPC


class PreviewTrendTemperedMPC(PreviewEvidenceTemperedMPC):
    def __init__(self, *args, trend_samples=5, trend_threshold=2.25, trend_span=1.5, **kwargs):
        if trend_samples not in (5, 7) or trend_threshold <= 0 or trend_span <= 0:
            raise ValueError('Invalid trend schedule')
        indices = np.arange(trend_samples, dtype=float) - (trend_samples - 1) / 2
        self.trend_weights = indices / np.linalg.norm(indices)
        self.trend_samples = trend_samples
        self.trend_threshold = trend_threshold
        self.trend_span = trend_span
        super().__init__(*args, **kwargs)

    def feedback_state(self, current, measurement, dt):
        end = self.k - self.delay
        evidence = 0.
        trend = 0.
        if end >= self.trend_samples - 1:
            lo = end - self.trend_samples + 1
            readings = [*self.measurements[lo:end], measurement]
            nominal = [self.open_outputs[j][self.index] for j in range(lo, end + 1)]
            residual = np.subtract(readings, nominal)
            evidence = abs(float(np.mean(residual[-5:])))
            trend = abs(float(residual @ self.trend_weights)) / self.noise_std
        position_gate = float(np.clip((evidence - .004) / self.evidence_scale, 0, 1))
        slope_gate = float(np.clip((trend - self.trend_threshold) / self.trend_span, 0, 1))
        power = self.quiet_power + (2 - self.quiet_power) * max(position_gate, slope_gate)
        self.likelihood_power = power
        try:
            state = PreviewTemperedPulseMPC.feedback_state(self, current, measurement, dt)
        finally:
            self.likelihood_power = 2.
        self.posterior_log[-1].update(likelihood_power_used=power, averaged_residual=evidence,
                                      standardized_residual_trend=trend)
        return state

    def to_config(self):
        return dict(super().to_config(), likelihood_schedule='position_and_standardized_residual_trend',
                    trend_samples=self.trend_samples, trend_threshold=self.trend_threshold, trend_span=self.trend_span)
