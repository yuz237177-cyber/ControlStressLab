"""Apply a declared causal smoothing step to the bounded MPC command."""

import numpy as np

from preview_tempered_pulse_mpc import PreviewTemperedPulseMPC


class PreviewSmoothedCommandMPC(PreviewTemperedPulseMPC):
    def __init__(self, *args, quiet_alpha=.45, fast_alpha=.80,
                 internal_reference_offset=.004, **kwargs):
        if not 0 < quiet_alpha <= fast_alpha <= 1:
            raise ValueError('Invalid command smoothing coefficients')
        self.quiet_alpha = quiet_alpha
        self.fast_alpha = fast_alpha
        self.internal_reference_offset = internal_reference_offset
        super().__init__(*args, **kwargs)

    def reference_targets(self, positions, dt):
        return super().reference_targets(positions, dt) + np.where(
            positions * dt >= .5 - 1e-12, self.internal_reference_offset, 0.)

    def command(self, reference, measurement, dt):
        optimum = super().command(reference, measurement, dt)
        row = self._observer_log[-1]
        # Leave the known-reference startup response intact. Within the disturbance
        # window respond faster once the estimated output has clearly departed.
        if self.k * dt < 1.2 - 1e-12:
            alpha = 1.
        else:
            error = abs(reference + self.internal_reference_offset - row['estimated_output'])
            weight = float(np.clip((error - .008) / .028, 0, 1))
            alpha = (1 - weight) * self.quiet_alpha + weight * self.fast_alpha
        request = self.last_u + alpha * (optimum - self.last_u)
        row.update(raw_mpc_command=optimum, command_smoothing_alpha=alpha, requested_input=request,
                   internal_target=reference + (self.internal_reference_offset if self.k * dt >= .5 - 1e-12 else 0.))
        return float(request)

    def to_config(self):
        return dict(super().to_config(), post_mpc_command_smoothing=True, quiet_alpha=self.quiet_alpha,
                    fast_alpha=self.fast_alpha, smoothing_start_s=1.2, smoothing_deadband_m=.008,
                    smoothing_transition_m=.028, internal_reference_offset=self.internal_reference_offset,
                    offset_counts_as_tracking_error=True, external_reference_unchanged=True)
