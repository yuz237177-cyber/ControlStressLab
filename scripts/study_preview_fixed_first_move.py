"""Six fixed baseline/current-move/explicit reserve combinations."""
import itertools
import study_preview_tenth_second as study
from research_development_phase import run
if __name__=='__main__':
    assert study.read(study.ROOT/'outputs/preview-first-move-software-2026-11-03/receipt.json')['passed']
    specs=[dict(controller_type='fixed_first_move',parameters=dict(first_move_l1=w,internal_reference_offset=o,fixed_move_weight=.0003,
        likelihood_power=2.,no_pulse_prior=.1,history_window_s=2.4,solver='bvls',solver_iterations=200)) for w,o in itertools.product((.00003,.0001,.0003),(.002,.004))]
    run('fixed-first-move','docs/PREVIEW_TENTH_FIXED_FIRST_MOVE_PROTOCOL.md','preview_fixed_first_move_mpc','PreviewFixedFirstMoveMPC',specs,
        ['scripts/study_preview_fixed_first_move.py','scripts/preview_fixed_first_move_mpc.py','scripts/preview_first_move_l1_mpc.py',
         'scripts/preview_excursion_cost_mpc.py','scripts/preview_tempered_pulse_mpc.py','scripts/preview_posterior_pulse_mpc.py',
         'scripts/preview_tv_clarabel_mpc.py','scripts/preview_event_reserve_mpc.py'],253021)
