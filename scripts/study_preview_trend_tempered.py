"""Compare four predeclared position-and-trend settings."""

import itertools

from research_development_phase import run


if __name__ == '__main__':
    specs = [dict(controller_type='trend_tempered', parameters=dict(
        trend_samples=samples, trend_threshold=2.25, trend_span=span, quiet_power=1.,
        evidence_scale=.006, internal_reference_offset=.004, no_pulse_prior=.1,
        move_weight=.0003, history_window_s=2.4, solver='bvls', solver_iterations=200))
        for samples, span in itertools.product((5, 7), (1.5, 2.5))]
    run('trend-tempered', 'docs/PREVIEW_TENTH_TREND_TEMPERED_PROTOCOL.md',
        'preview_trend_tempered_mpc', 'PreviewTrendTemperedMPC', specs,
        ['scripts/study_preview_trend_tempered.py', 'scripts/preview_trend_tempered_mpc.py',
         'scripts/preview_evidence_tempered_mpc.py', 'scripts/preview_tempered_pulse_mpc.py',
         'scripts/preview_posterior_pulse_mpc.py'], 256021)
