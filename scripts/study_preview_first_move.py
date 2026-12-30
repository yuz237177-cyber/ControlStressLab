"""Three first-move epigraph weights; no new data until qualification."""
import study_preview_tenth_second as study
from research_development_phase import run
if __name__=='__main__':
    assert study.read(study.ROOT/'outputs/preview-first-move-software-2026-11-03/receipt.json')['passed']
    specs=[dict(controller_type='first_move_l1',parameters=dict(first_move_l1=w,quiet_floor=.0012,excursion_span=.01,likelihood_power=2.,
        no_pulse_prior=.1,history_window_s=2.4,solver='bvls',solver_iterations=200)) for w in (.00003,.0001,.0003)]
    run('first-move-l1','docs/PREVIEW_TENTH_FIRST_MOVE_L1_PROTOCOL.md','preview_first_move_l1_mpc','PreviewFirstMoveL1MPC',specs,
        ['scripts/study_preview_first_move.py','scripts/preview_first_move_l1_mpc.py','scripts/preview_excursion_cost_mpc.py',
         'scripts/preview_tempered_pulse_mpc.py','scripts/preview_posterior_pulse_mpc.py','scripts/preview_tv_clarabel_mpc.py','scripts/preview_event_reserve_mpc.py'],252021)
