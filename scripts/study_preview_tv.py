"""Direct TV-penalized MPC on observed inputs; no hidden extra validation."""
import itertools,json,random,sys
from pathlib import Path
import study_preview_tenth_second as study
import study_preview_weighted as common
import frozen_preview_evaluation as evaluator
from controlstresslab.experiment import atomic_json,sha
OUT=study.OUT/'tv';PROTOCOL=study.ROOT/'docs/PREVIEW_TENTH_TV_PROTOCOL.md';MODULE='preview_tv_mpc';CLASS='PreviewTVMPC'
def develop():
    if OUT.exists():raise FileExistsError(OUT)
    assert study.read(study.ROOT/'outputs/preview-tv-software-r2-2026-11-03/receipt.json')['passed']
    OUT.mkdir();cases=study.read(study.OUT/'development/plan.json')['cases']+study.read(study.OUT/'validation/plan.json')['cases']+study.read(study.OUT/'validation-r2/plan.json')['cases']
    version=study.read(study.OUT/'frozen-r2/selection.json')['source_sha256'];study.assert_sources(version)
    for p in (Path(__file__),PROTOCOL,study.ROOT/'scripts/preview_event_reserve_mpc.py',study.ROOT/'scripts/preview_tv_mpc.py'):
        version[p.relative_to(study.ROOT).as_posix()]=sha(p)
    atomic_json(OUT/'source-sha256.json',version);(OUT/'protocol.md').write_bytes(PROTOCOL.read_bytes())
    for name in version:
        dest=OUT/'source'/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes((study.ROOT/name).read_bytes())
    specs=[dict(controller_type='tv',parameters=dict(ridge=.25,start_penalty=6.,end_penalty=2.,solver='bvls',solver_iterations=200,
        history_window_s=2.4,l1_weight=w,l2_move_weight=1e-5,reference_reserve_offset=o)) for w,o in itertools.product((.003,.01,.03),(0.,.008))]
    indices=study.read(study.OUT/'kalman/screening/plan.json')['case_indices']
    screen=OUT/'screening';screen.mkdir();atomic_json(screen/'plan.json',dict(created=study.now(),case_indices=indices,candidates=specs,expected_runs=288,source_sha256=version))
    jobs=common.jobs_for(screen,cases,list(enumerate(specs)),indices);random.Random(242061).shuffle(jobs)
    rs=evaluator.execute(screen,jobs,MODULE,CLASS);scores=[common.score(rs,i,p) for i,p in enumerate(specs)]
    selected=sorted([s for s in scores if s['passes']==s['cases']==48],key=lambda s:(s['worst_nrmse'],s['worst_variation'],s['candidate_id']))[:3]
    atomic_json(screen/'summary.json',dict(runs=288,candidates=scores,selected_for_full_development=selected));print('SCREEN',json.dumps(scores),flush=True)
    if not selected:
        atomic_json(OUT/'selection.json',dict(eligible=False,chosen=None,created=study.now(),full_runs=0,futility_stop=True,source_sha256=version));return
    full=OUT/'full';full.mkdir();atomic_json(full/'plan.json',dict(created=study.now(),cases=cases,candidates=selected,expected_runs=424*len(selected),source_sha256=version))
    jobs=common.jobs_for(full,cases,[(s['candidate_id'],s) for s in selected]);random.Random(242071).shuffle(jobs)
    rs=evaluator.execute(full,jobs,MODULE,CLASS);scores=[common.score(rs,s['candidate_id'],{k:s[k] for k in ('controller_type','parameters')}) for s in selected]
    study.assert_sources(version);atomic_json(full/'summary.json',dict(runs=len(rs),candidates=scores,all_source_hashes_match=True))
    eligible=[s for s in scores if s['passes']==s['cases']==424]
    atomic_json(OUT/'selection.json',dict(eligible=bool(eligible),chosen=min(eligible,key=lambda s:(s['worst_nrmse'],s['worst_variation'],s['candidate_id'])) if eligible else None,
        created=study.now(),full_results_sha256=sha(full/'results.json'),source_sha256=version))
    print('FULL',json.dumps(scores),flush=True)
if __name__=='__main__':develop()
