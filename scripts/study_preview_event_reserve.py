"""Joint smooth-cost and retractable-position reserve, with declared futility stopping."""
import json,random,sys
from pathlib import Path
import study_preview_tenth_second as study
import study_preview_weighted as common
import frozen_preview_evaluation as evaluator
from controlstresslab.experiment import atomic_json,sha
OUT=study.OUT/'event-reserve';PROTOCOL=study.ROOT/'docs/PREVIEW_TENTH_EVENT_RESERVE_PROTOCOL.md';MODULE='preview_event_reserve_mpc';CLASS='PreviewEventReserveMPC'
def develop():
    if OUT.exists():raise FileExistsError(OUT)
    OUT.mkdir();cases=study.read(study.OUT/'development/plan.json')['cases']+study.read(study.OUT/'validation/plan.json')['cases']+study.read(study.OUT/'validation-r2/plan.json')['cases']
    version=study.read(study.OUT/'frozen-r2/selection.json')['source_sha256'];study.assert_sources(version)
    for p in (Path(__file__),PROTOCOL,study.ROOT/'scripts/preview_event_reserve_mpc.py'):
        version[p.relative_to(study.ROOT).as_posix()]=sha(p)
    atomic_json(OUT/'source-sha256.json',version);(OUT/'protocol.md').write_bytes(PROTOCOL.read_bytes())
    for name in version:
        dest=OUT/'source'/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes((study.ROOT/name).read_bytes())
    specs=[dict(controller_type='event_reserve',parameters=dict(ridge=.25,start_penalty=6.,end_penalty=2.,solver='bvls',solver_iterations=200,
        quiet_low=.0015,quiet_high=.0025,active_weight=.0006,evidence_threshold=24.,positive_active_weight=.0015,history_window_s=2.4,reference_reserve_offset=o))
        for o in (0.,.004,.008,.012)]
    indices=study.read(study.OUT/'kalman/screening/plan.json')['case_indices']
    screen=OUT/'screening';screen.mkdir();atomic_json(screen/'plan.json',dict(created=study.now(),case_indices=indices,candidates=specs,expected_runs=192,source_sha256=version))
    jobs=common.jobs_for(screen,cases,list(enumerate(specs)),indices);random.Random(242041).shuffle(jobs)
    rs=evaluator.execute(screen,jobs,MODULE,CLASS);scores=[common.score(rs,i,p) for i,p in enumerate(specs)]
    eligible=[s for s in scores if s['passes']==s['cases']==48]
    selected=sorted(eligible,key=lambda s:(s['worst_nrmse'],s['worst_variation'],s['candidate_id']))[:3]
    atomic_json(screen/'summary.json',dict(runs=192,candidates=scores,selected_for_full_development=selected));print('SCREEN',json.dumps(scores),flush=True)
    if not selected:
        atomic_json(OUT/'selection.json',dict(eligible=False,chosen=None,created=study.now(),full_runs=0,futility_stop=True,source_sha256=version));return
    full=OUT/'full';full.mkdir();atomic_json(full/'plan.json',dict(created=study.now(),cases=cases,candidates=selected,expected_runs=424*len(selected),source_sha256=version))
    jobs=common.jobs_for(full,cases,[(s['candidate_id'],s) for s in selected]);random.Random(242051).shuffle(jobs)
    rs=evaluator.execute(full,jobs,MODULE,CLASS);scores=[common.score(rs,s['candidate_id'],{k:s[k] for k in ('controller_type','parameters')}) for s in selected]
    study.assert_sources(version);atomic_json(full/'summary.json',dict(runs=len(rs),candidates=scores,all_source_hashes_match=True))
    eligible=[s for s in scores if s['passes']==s['cases']==424]
    atomic_json(OUT/'selection.json',dict(eligible=bool(eligible),chosen=min(eligible,key=lambda s:(s['worst_nrmse'],s['worst_variation'],s['candidate_id'])) if eligible else None,
        created=study.now(),full_results_sha256=sha(full/'results.json'),source_sha256=version))
    print('FULL',json.dumps(scores),flush=True)
if __name__=='__main__':develop()
