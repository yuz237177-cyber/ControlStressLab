"""Six fixed powered-likelihood settings on observed inputs only."""
import itertools
import study_preview_tenth_second as study
from research_development_phase import run
if __name__=='__main__':
    assert study.read(study.ROOT/'outputs/preview-tempered-software-r2-2026-11-03/receipt.json')['passed']
    specs=[dict(controller_type='tempered_pulse',parameters=dict(likelihood_power=b,no_pulse_prior=.1,move_weight=w,history_window_s=2.4,solver='bvls',solver_iterations=200))
        for b,w in itertools.product((2.,4.,8.),(.0003,.001))]
    run('tempered','docs/PREVIEW_TENTH_TEMPERING_PROTOCOL.md','preview_tempered_pulse_mpc','PreviewTemperedPulseMPC',specs,
        ['scripts/study_preview_tempered.py','scripts/preview_tempered_pulse_mpc.py','scripts/preview_posterior_pulse_mpc.py'],249021)
