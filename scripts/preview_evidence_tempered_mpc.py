"""Use sustained output residuals to adjust the pulse likelihood online."""

import numpy as np

from preview_tempered_pulse_mpc import PreviewTemperedPulseMPC


class PreviewEvidenceTemperedMPC(PreviewTemperedPulseMPC):
    def __init__(self, *args, quiet_power=1.0, evidence_scale=0.010,
                 internal_reference_offset=0.004, **kwargs):
        if not 1 <= quiet_power < 2 or evidence_scale <= 0:
            raise ValueError('Invalid likelihood schedule')
        self.quiet_power = quiet_power
        self.evidence_scale = evidence_scale
        self.internal_reference_offset = internal_reference_offset
        super().__init__(*args, likelihood_power=2.0, **kwargs)

    def feedback_state(self, current, measurement, dt):
        end = self.k - self.delay
        count = 5
        evidence = 0.0
        if end >= count - 1:
            lo = end - count + 1
            observed = [*self.measurements[lo:end], measurement]
            nominal = [self.open_outputs[j][self.index] for j in range(lo, end + 1)]
            evidence = abs(float(np.mean(np.subtract(observed, nominal))))
        confidence = float(np.clip((evidence - 0.004) / self.evidence_scale, 0, 1))
        self.likelihood_power = self.quiet_power + (2 - self.quiet_power) * confidence
        try:
            state = super().feedback_state(current, measurement, dt)
        finally:
            power = self.likelihood_power
            self.likelihood_power = 2.0
        self.posterior_log[-1].update(likelihood_power_used=power, averaged_residual=evidence)
        return state

    def reference_targets(self, positions, dt):
        external = super().reference_targets(positions, dt)
        return external + np.where(positions * dt >= .5 - 1e-12, self.internal_reference_offset, 0.)

    def command(self, reference, measurement, dt):
        result = super().command(reference, measurement, dt)
        self._observer_log[-1]['internal_target'] = reference + (
            self.internal_reference_offset if self.k * dt >= .5 - 1e-12 else 0.)
        return result

    def to_config(self):
        config = super().to_config()
        config.pop('working_likelihood_variance')
        return dict(config, likelihood_schedule='mean_of_five_arrived_residuals', quiet_power=self.quiet_power,
                    evidence_scale=self.evidence_scale, evidence_deadband=.004, evidence_samples=5,
                    internal_reference_offset=self.internal_reference_offset, external_reference_unchanged=True,
                    offset_counts_as_tracking_error=True)
