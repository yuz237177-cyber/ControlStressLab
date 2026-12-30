"""Six fixed identified-inertia schedules and explicit tiny target offsets."""
import itertools
import study_preview_tenth_second as study
from research_development_phase import run
if __name__=='__main__':
    assert study.read(study.ROOT/'outputs/preview-tempered-software-r2-2026-11-03/receipt.json')['passed']
    specs=[dict(controller_type='scheduled_posterior',parameters=dict(quiet_base=q,internal_reference_offset=o,minimum_move_weight=.0002,mass_power=2.,
        likelihood_power=2.,no_pulse_prior=.1,history_window_s=2.4,solver='bvls',solver_iterations=200)) for q,o in itertools.product((.0015,.002,.0025),(0.,.002))]
    run('scheduled-posterior','docs/PREVIEW_TENTH_SCHEDULED_POSTERIOR_PROTOCOL.md','preview_scheduled_posterior_mpc','PreviewScheduledPosteriorMPC',specs,
        ['scripts/study_preview_scheduled_posterior.py','scripts/preview_scheduled_posterior_mpc.py','scripts/preview_tempered_pulse_mpc.py','scripts/preview_posterior_pulse_mpc.py'],250021)
