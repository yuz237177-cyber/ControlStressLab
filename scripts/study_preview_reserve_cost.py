"""Six predeclared reserve-aware candidates; no physical target relaxation."""
import itertools,json,random,sys
from pathlib import Path
import study_preview_tenth_second as study
import study_preview_weighted as common
import frozen_preview_evaluation as evaluator
from controlstresslab.experiment import atomic_json,sha
OUT=study.OUT/'reserve-cost';PROTOCOL=study.ROOT/'docs/PREVIEW_TENTH_RESERVE_COST_PROTOCOL.md'
MODULE='preview_asymmetric_cost_mpc';CLASS='PreviewAsymmetricCostMPC'
PARAMETERS=[dict(controller_type='reserve_cost',parameters=dict(ridge=.25,start_penalty=6.,end_penalty=2.,solver='bvls',solver_iterations=200,
    quiet_low=lo,quiet_high=.002,active_weight=.0003,evidence_threshold=24.,positive_active_weight=pos))
    for lo,pos in itertools.product((.001,.0012),(.0004,.0006,.001))]
def develop():
    if OUT.exists():raise FileExistsError(OUT)
    assert not (study.OUT/'frozen').exists();OUT.mkdir();cases=study.read(study.OUT/'development/plan.json')['cases']
    sources=study.read(study.OUT/'source-sha256.json');study.assert_sources(sources)
    for p in (Path(__file__),Path(common.__file__),Path(evaluator.__file__),PROTOCOL,
        study.ROOT/'scripts/preview_evidence_weighted_mpc.py',study.ROOT/'scripts/preview_guarded_pulse_mpc.py',
        study.ROOT/'scripts/preview_mass_scheduled_mpc.py',study.ROOT/'scripts/preview_asymmetric_cost_mpc.py'):
        sources[p.relative_to(study.ROOT).as_posix()]=sha(p)
    atomic_json(OUT/'source-sha256.json',sources);(OUT/'protocol.md').write_bytes(PROTOCOL.read_bytes())
    for name in sources:
        dest=OUT/'source'/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes((study.ROOT/name).read_bytes())
    full=OUT/'full';full.mkdir();atomic_json(full/'plan.json',dict(created=study.now(),cases=cases,candidates=PARAMETERS,expected_runs=480,source_sha256=sources))
    jobs=common.jobs_for(full,cases,list(enumerate(PARAMETERS)));random.Random(222111).shuffle(jobs)
    rs=evaluator.execute(full,jobs,MODULE,CLASS);scores=[common.score(rs,i,p) for i,p in enumerate(PARAMETERS)]
    study.assert_sources(sources);atomic_json(full/'summary.json',dict(runs=480,candidates=scores,all_source_hashes_match=True))
    eligible=[s for s in scores if s['passes']==s['cases']==80]
    atomic_json(OUT/'selection.json',dict(eligible=bool(eligible),chosen=min(eligible,key=lambda s:(s['worst_nrmse'],s['worst_variation'],s['candidate_id'])) if eligible else None,
        created=study.now(),full_results_sha256=sha(full/'results.json'),source_sha256=sources))
    print('FULL',json.dumps(scores),flush=True)
if __name__=='__main__':
    if sys.argv[1]=='develop':develop()
    elif sys.argv[1]=='validate':evaluator.validate(OUT/'selection.json',MODULE,CLASS)
    elif sys.argv[1]=='long':evaluator.long(MODULE,CLASS)
