"""Shared fixed-budget screening on observed inputs. Never generates fresh inputs."""
import json,random
from pathlib import Path
import study_preview_tenth_second as study
import study_preview_weighted as common
import frozen_preview_evaluation as evaluator
from controlstresslab.experiment import atomic_json,sha
def run(name,protocol,module,cls,specs,extra_sources,seed):
    out=study.OUT/name
    if out.exists():raise FileExistsError(out)
    out.mkdir();cases=sum((study.read(study.OUT/p/'plan.json')['cases'] for p in ('development','validation','validation-r2')),[])
    assert len(cases)==424
    version=study.read(study.OUT/'frozen-r2/selection.json')['source_sha256'];study.assert_sources(version)
    for p in [Path(__file__),study.ROOT/protocol,*[study.ROOT/p for p in extra_sources]]:version[p.relative_to(study.ROOT).as_posix()]=sha(p)
    atomic_json(out/'source-sha256.json',version);(out/'protocol.md').write_bytes((study.ROOT/protocol).read_bytes())
    for name in version:
        target=out/'source'/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((study.ROOT/name).read_bytes())
    indices=study.read(study.OUT/'kalman/screening/plan.json')['case_indices'];screen=out/'screening';screen.mkdir()
    atomic_json(screen/'plan.json',dict(created=study.now(),case_indices=indices,candidates=specs,expected_runs=48*len(specs),source_sha256=version))
    jobs=common.jobs_for(screen,cases,list(enumerate(specs)),indices);random.Random(seed).shuffle(jobs)
    rs=evaluator.execute(screen,jobs,module,cls);scores=[common.score(rs,i,p) for i,p in enumerate(specs)]
    selected=sorted([s for s in scores if s['passes']==s['cases']==48],key=lambda s:(s['worst_nrmse'],s['worst_variation'],s['candidate_id']))[:3]
    atomic_json(screen/'summary.json',dict(runs=len(rs),candidates=scores,selected_for_full_development=selected));print('SCREEN',json.dumps(scores),flush=True)
    if not selected:
        atomic_json(out/'selection.json',dict(eligible=False,chosen=None,created=study.now(),full_runs=0,futility_stop=True,source_sha256=version));return
    full=out/'full';full.mkdir();atomic_json(full/'plan.json',dict(created=study.now(),cases=cases,candidates=selected,expected_runs=424*len(selected),source_sha256=version))
    jobs=common.jobs_for(full,cases,[(s['candidate_id'],s) for s in selected]);random.Random(seed+1).shuffle(jobs)
    rs=evaluator.execute(full,jobs,module,cls);scores=[common.score(rs,s['candidate_id'],{k:s[k] for k in ('controller_type','parameters')}) for s in selected]
    study.assert_sources(version);atomic_json(full/'summary.json',dict(runs=len(rs),candidates=scores,all_source_hashes_match=True))
    eligible=[s for s in scores if s['passes']==s['cases']==424]
    atomic_json(out/'selection.json',dict(eligible=bool(eligible),chosen=min(eligible,key=lambda s:(s['worst_nrmse'],s['worst_variation'],s['candidate_id'])) if eligible else None,
        created=study.now(),full_results_sha256=sha(full/'results.json'),source_sha256=version));print('FULL',json.dumps(scores),flush=True)
