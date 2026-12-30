"""Compare declared command smoothing coefficients on the observed development cases."""

import itertools

from research_development_phase import run


if __name__ == '__main__':
    specs = [dict(controller_type='smoothed_command', parameters=dict(
        quiet_alpha=quiet, fast_alpha=fast, internal_reference_offset=.004,
        likelihood_power=2., no_pulse_prior=.1, move_weight=.0003,
        history_window_s=2.4, solver='bvls', solver_iterations=200))
        for quiet, fast in itertools.product((.35, .55), (.75, 1.))]
    run('command-smoothing', 'docs/PREVIEW_TENTH_COMMAND_SMOOTHING_PROTOCOL.md',
        'preview_smoothed_command_mpc', 'PreviewSmoothedCommandMPC', specs,
        ['scripts/study_preview_command_smoothing.py', 'scripts/preview_smoothed_command_mpc.py',
         'scripts/preview_tempered_pulse_mpc.py', 'scripts/preview_posterior_pulse_mpc.py'], 255021)
