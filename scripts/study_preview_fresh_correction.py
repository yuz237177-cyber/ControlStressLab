"""Explicitly convert failed fresh inputs to development; freeze again before new data."""
import itertools,json,random,shutil,sys
from pathlib import Path
import study_preview_tenth_second as study
import study_preview_weighted as common
import frozen_preview_evaluation as evaluator
from controlstresslab.experiment import atomic_json,sha
from controlstresslab.tuning_protocol import input_payload,digest
OUT=study.OUT/'fresh-correction';PROTOCOL=study.ROOT/'docs/PREVIEW_TENTH_FRESH_FAILURE_PROTOCOL.md'
MODULE='preview_asymmetric_cost_mpc';CLASS='PreviewAsymmetricCostMPC'
def parameters():
    original=study.read(study.OUT/'frozen/selection.json')['chosen']['parameters']
    return [dict(controller_type='reserve_cost',parameters=dict(original,active_weight=a)) for a in (.00015,.0002,.00025)]
def develop():
    if OUT.exists():raise FileExistsError(OUT)
    assert study.read(study.OUT/'validation/summary.json')['preview_passes']==170
    cases=study.read(study.OUT/'development/plan.json')['cases']+study.read(study.OUT/'validation/plan.json')['cases']
    assert len(cases)==len({digest(input_payload(c['config'])) for c in cases})==252
    OUT.mkdir();version=study.read(study.OUT/'frozen/selection.json')['source_sha256'];study.assert_sources(version)
    for p in (Path(__file__),PROTOCOL):version[p.relative_to(study.ROOT).as_posix()]=sha(p)
    atomic_json(OUT/'source-sha256.json',version);(OUT/'protocol.md').write_bytes(PROTOCOL.read_bytes())
    for name in version:
        dest=OUT/'source'/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes((study.ROOT/name).read_bytes())
    first=study.read(study.OUT/'reserve-cost/full/results.json');fresh=study.read(study.OUT/'validation/results.json')
    anchors=[r for r in first if r['candidate_id']==2]+[r for r in fresh if r['method']=='preview']
    atomic_json(OUT/'anchor-reused.json',dict(new_executions=0,records=anchors,
        source_files_sha256={str(p.relative_to(study.ROOT)):sha(p) for p in (study.OUT/'reserve-cost/full/results.json',study.OUT/'validation/results.json')},
        scope='Existing 252 anchor trajectories cited, no rerun and no new-validation claim'))
    specs=parameters();full=OUT/'full';full.mkdir()
    atomic_json(full/'plan.json',dict(created=study.now(),cases=cases,candidates=specs,expected_runs=756,source_sha256=version,
        prior_failed_validation_is_now_development=True))
    jobs=common.jobs_for(full,cases,list(enumerate(specs)));random.Random(232021).shuffle(jobs)
    rs=evaluator.execute(full,jobs,MODULE,CLASS);scores=[common.score(rs,i,p) for i,p in enumerate(specs)]
    study.assert_sources(version);atomic_json(full/'summary.json',dict(runs=756,candidates=scores,all_source_hashes_match=True))
    eligible=[s for s in scores if s['passes']==s['cases']==252]
    atomic_json(OUT/'selection.json',dict(eligible=bool(eligible),chosen=min(eligible,key=lambda s:(s['worst_nrmse'],s['worst_variation'],s['candidate_id'])) if eligible else None,
        created=study.now(),full_results_sha256=sha(full/'results.json'),source_sha256=version))
    print('FULL',json.dumps(scores),flush=True)
def validation_cases():
    cases=[]
    for i,seed in enumerate(range(233101,233105)):cases+=study.space_filling(32,seed,234001+32*i)
    cases+=study.corners(233991)
    for i,(m,d) in enumerate(itertools.product((.5,1.15,1.8),(0.,.02,.06,.1))):
        cases.append(dict(family='no_load',config=study.case(m,d,0.,1.2,.6,234201+i)))
    return cases
def validate():
    selection=study.read(OUT/'selection.json');assert selection['eligible']
    assert study.read(OUT/'full/independent-raw-audit.json')['passed']
    version=selection['source_sha256'];study.assert_sources(version);chosen=selection['chosen'];frozen=study.OUT/'frozen-r2'
    if frozen.exists():raise FileExistsError(frozen)
    frozen.mkdir();atomic_json(frozen/'selection.json',dict(created=study.now(),chosen=chosen,source_sha256=version,
        factory_module=MODULE,factory_class=CLASS,development_selection_sha256=sha(OUT/'selection.json'),
        development_results_sha256=selection['full_results_sha256'],unseen_design_not_generated_yet=True,round=2))
    shutil.copytree(OUT/'source',frozen/'source');print('FROZEN-R2',json.dumps(chosen),flush=True)
    cases=validation_cases();observed=study.previous_inputs()
    for item in study.read(OUT/'full/plan.json')['cases']:observed.setdefault(digest(input_payload(item['config'])),'current-r2-development')
    hashes=[digest(input_payload(c['config'])) for c in cases];assert len(set(hashes))==172 and not set(hashes)&observed.keys()
    atomic_json(frozen/'observed-input-index.json',observed);folder=study.OUT/'validation-r2';folder.mkdir()
    atomic_json(folder/'plan.json',dict(created=study.now(),cases=cases,expected_runs=344,input_sha256=hashes,
        freeze_sha256=sha(frozen/'selection.json'),all_inputs_distinct_from_observed=True,observed_unique_inputs=len(observed),round=2))
    jobs=common.jobs_for(folder,cases,[(chosen['candidate_id'],chosen)]);jobs+=study.jobs_for(folder,cases,[('baseline',-1,{})]);random.Random(233021).shuffle(jobs)
    rs=evaluator.execute(folder,jobs,MODULE,CLASS);study.assert_sources(version)
    rows=[r for r in rs if r['method']=='preview'];base=[r for r in rs if r['method']=='baseline']
    result=dict(runs=344,preview_cases=172,preview_passes=sum(r['passed'] for r in rows),preview_worst_nrmse=max(r['nrmse'] for r in rows),
        preview_worst_variation=max(r['input_variation_rate'] for r in rows),baseline_passes=sum(r['passed'] for r in base),
        all_source_hashes_match=True,frozen_selection_sha256=sha(frozen/'selection.json'),round=2,
        conclusion='passed_all_finite_fresh_cases' if all(r['passed'] for r in rows) else 'failed_fresh_cases_no_retuning_on_this_set')
    atomic_json(folder/'summary.json',result);print('VALIDATION-R2',json.dumps(result),flush=True)
def long():
    freeze=study.read(study.OUT/'frozen-r2/selection.json');chosen=freeze['chosen'];version=freeze['source_sha256'];study.assert_sources(version)
    folder=study.OUT/'long-r2'
    if folder.exists():raise FileExistsError(folder)
    folder.mkdir();cases=[dict(family='long_pulse',config=study.case(m,d,a,7.8,2.4,235001+i,120.))
        for i,(m,d,a) in enumerate(itertools.product((.5,1.8),(0.,.1),(-2.,2.)))]
    cases += [dict(family='long_no_load',config=study.case(m,d,0.,1.2,.6,235101+i,120.))
        for i,(m,d) in enumerate(itertools.product((.5,1.8),(0.,.1)))]
    atomic_json(folder/'plan.json',dict(created=study.now(),cases=cases,expected_runs=12,tail_window_s=[110,120],tail_error_limit=.01,
        frozen_selection_sha256=sha(study.OUT/'frozen-r2/selection.json'),round=2))
    rs=evaluator.execute(folder,common.jobs_for(folder,cases,[(chosen['candidate_id'],chosen)]),MODULE,CLASS);study.assert_sources(version)
    atomic_json(folder/'summary.json',dict(runs=12,recovery_passes=sum(r['long_recovery_passed'] for r in rs),
        worst_tail_error=max(r['tail_max_error'] for r in rs),full_120s_nrmse_is_not_the_12s_target=True,all_source_hashes_match=True,round=2))
if __name__=='__main__':{'develop':develop,'validate':validate,'long':long}[sys.argv[1]]()
