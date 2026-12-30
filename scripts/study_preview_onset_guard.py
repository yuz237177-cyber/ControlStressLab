"""Compare two onset-range grace intervals with fixed first-move MPC."""

from research_development_phase import run


if __name__ == '__main__':
    specs = [dict(controller_type='onset_guard', parameters=dict(
        initial_observation_s=duration, first_move_l1=.0003, internal_reference_offset=.004,
        fixed_move_weight=.0003, no_pulse_prior=.1, history_window_s=2.4,
        solver='bvls', solver_iterations=200)) for duration in (.6, 1.2)]
    run('onset-guard', 'docs/PREVIEW_TENTH_ONSET_GUARD_PROTOCOL.md', 'preview_onset_guard_mpc',
        'PreviewOnsetGuardMPC', specs, ['scripts/study_preview_onset_guard.py',
        'scripts/preview_onset_guard_mpc.py', 'scripts/preview_fixed_first_move_mpc.py',
        'scripts/preview_first_move_l1_mpc.py', 'scripts/preview_excursion_cost_mpc.py',
        'scripts/preview_tempered_pulse_mpc.py', 'scripts/preview_posterior_pulse_mpc.py',
        'scripts/preview_tv_clarabel_mpc.py', 'scripts/preview_event_reserve_mpc.py'], 257021)
