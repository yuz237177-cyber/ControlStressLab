"""Four fixed continuous excursion schedules, original constraints intact."""
import itertools
import study_preview_tenth_second as study
from research_development_phase import run
if __name__=='__main__':
    assert study.read(study.ROOT/'outputs/preview-tempered-software-r2-2026-11-03/receipt.json')['passed']
    specs=[dict(controller_type='excursion_cost',parameters=dict(quiet_floor=q,excursion_span=s,likelihood_power=2.,no_pulse_prior=.1,
        history_window_s=2.4,solver='bvls',solver_iterations=200)) for q,s in itertools.product((.0008,.0012),(.01,.02))]
    run('excursion-cost','docs/PREVIEW_TENTH_EXCURSION_COST_PROTOCOL.md','preview_excursion_cost_mpc','PreviewExcursionCostMPC',specs,
        ['scripts/study_preview_excursion_cost.py','scripts/preview_excursion_cost_mpc.py','scripts/preview_tempered_pulse_mpc.py','scripts/preview_posterior_pulse_mpc.py'],251021)
