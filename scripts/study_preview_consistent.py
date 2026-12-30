"""Study the bounded-hypothesis repair and preserve every earlier failed attempt."""
import json,random,sys
from pathlib import Path
import study_preview_tenth_second as study
import study_preview_weighted as common
import frozen_preview_evaluation as evaluator
from controlstresslab.experiment import atomic_json,sha
OUT=study.OUT/'consistent';PROTOCOL=study.ROOT/'docs/PREVIEW_TENTH_CONSISTENT_PROTOCOL.md'
MODULE='preview_consistent_pulse_mpc';CLASS='PreviewConsistentPulseMPC'
def develop():
    if OUT.exists():raise FileExistsError(OUT)
    assert not (study.OUT/'frozen-r2').exists();OUT.mkdir()
    old=study.read(study.OUT/'frozen/selection.json');version=old['source_sha256'];study.assert_sources(version)
    for p in (Path(__file__),PROTOCOL,study.ROOT/'scripts/preview_windowed_pulse_mpc.py',study.ROOT/'scripts/preview_consistent_pulse_mpc.py'):
        version[p.relative_to(study.ROOT).as_posix()]=sha(p)
    atomic_json(OUT/'source-sha256.json',version);(OUT/'protocol.md').write_bytes(PROTOCOL.read_bytes())
    for name in version:
        dest=OUT/'source'/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes((study.ROOT/name).read_bytes())
    cases=study.read(study.OUT/'development/plan.json')['cases']+study.read(study.OUT/'validation/plan.json')['cases']
    specs=[dict(controller_type='consistent',parameters=dict(old['chosen']['parameters'],history_window_s=w)) for w in (1.2,2.4,4.8)]
    full=OUT/'full';full.mkdir();atomic_json(full/'plan.json',dict(created=study.now(),cases=cases,candidates=specs,expected_runs=756,source_sha256=version,
        prior_failed_validation_is_now_development=True,expired_ongoing_hypotheses_excluded=True))
    jobs=common.jobs_for(full,cases,list(enumerate(specs)));random.Random(232041).shuffle(jobs)
    rs=evaluator.execute(full,jobs,MODULE,CLASS);scores=[common.score(rs,i,p) for i,p in enumerate(specs)]
    study.assert_sources(version);atomic_json(full/'summary.json',dict(runs=756,candidates=scores,all_source_hashes_match=True))
    eligible=[s for s in scores if s['passes']==s['cases']==252]
    atomic_json(OUT/'selection.json',dict(eligible=bool(eligible),chosen=min(eligible,key=lambda s:(s['worst_nrmse'],s['worst_variation'],s['candidate_id'])) if eligible else None,
        created=study.now(),full_results_sha256=sha(full/'results.json'),source_sha256=version))
    print('FULL',json.dumps(scores),flush=True)
if __name__=='__main__':develop()
