"""Fixed eight-way inertia normalization and end-evidence cost comparison."""
import itertools
from research_development_phase import run
if __name__=='__main__':
    specs=[dict(controller_type='inertia_cost',parameters=dict(quiet_base=q,mass_power=p,end_penalty=e,negative_ratio=.3,positive_ratio=.75,
        history_window_s=2.4,internal_reference_offset=.004,ridge=.25,start_penalty=6.,evidence_threshold=24.,solver='bvls',solver_iterations=200))
        for q,p,e in itertools.product((.002,.003),(1.,2.),(2.,8.))]
    run('inertia-cost','docs/PREVIEW_TENTH_INERTIA_COST_PROTOCOL.md','preview_inertia_cost_mpc','PreviewInertiaCostMPC',specs,
        ['scripts/study_preview_inertia_cost.py','scripts/preview_inertia_cost_mpc.py'],248021)
