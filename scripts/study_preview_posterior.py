"""Integrated finite pulse hypothesis averaging, predeclared six candidates."""
import itertools
import study_preview_tenth_second as study
from research_development_phase import run
if __name__=='__main__':
    assert study.read(study.ROOT/'outputs/preview-posterior-software-2026-11-03/receipt.json')['passed']
    specs=[dict(controller_type='posterior_pulse',parameters=dict(no_pulse_prior=p,move_weight=w,history_window_s=2.4,
        solver='bvls',solver_iterations=200)) for p,w in itertools.product((.1,.5),(.0001,.0003,.001))]
    run('posterior','docs/PREVIEW_TENTH_POSTERIOR_PROTOCOL.md','preview_posterior_pulse_mpc','PreviewPosteriorPulseMPC',specs,
        ['scripts/study_preview_posterior.py','scripts/preview_posterior_pulse_mpc.py'],247021)
