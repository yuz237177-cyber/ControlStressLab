"""Second immutable freeze and genuinely new checks after the estimator-model repair."""
import json,random,shutil,sys
from pathlib import Path
import study_preview_tenth_second as study
import study_preview_weighted as common
import study_preview_fresh_correction as r2_design
import frozen_preview_evaluation as evaluator
from controlstresslab.experiment import atomic_json,sha
from controlstresslab.tuning_protocol import input_payload,digest
PHASE=study.OUT/'reference-reserve';MODULE='preview_reference_reserve_mpc';CLASS='PreviewReferenceReserveMPC'
def validate():
    selection=study.read(PHASE/'selection.json');assert selection['eligible']
    audit=study.read(PHASE/'full/independent-raw-audit.json');assert audit['passed'] and audit['direct_MHE_decision_checks']>0
    version=selection['source_sha256'];study.assert_sources(version)
    for p in (Path(__file__),Path(r2_design.__file__)):version[p.relative_to(study.ROOT).as_posix()]=sha(p)
    chosen=selection['chosen'];frozen=study.OUT/'frozen-r2'
    if frozen.exists():raise FileExistsError(frozen)
    frozen.mkdir();atomic_json(frozen/'selection.json',dict(created=study.now(),chosen=chosen,source_sha256=version,
        factory_module=MODULE,factory_class=CLASS,development_folder='reference-reserve/full',development_selection_sha256=sha(PHASE/'selection.json'),
        development_results_sha256=selection['full_results_sha256'],unseen_design_not_generated_yet=True,round=2))
    shutil.copytree(PHASE/'source',frozen/'source')
    for name in version:
        dest=frozen/'source'/name
        if not dest.exists():dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes((study.ROOT/name).read_bytes())
    print('FROZEN-R2',json.dumps(chosen),flush=True)
    cases=r2_design.validation_cases();observed=study.previous_inputs()
    for p in study.OUT.rglob('input.json'):observed.setdefault(digest(study.read(p)),p.relative_to(study.ROOT).as_posix())
    hashes=[digest(input_payload(c['config'])) for c in cases]
    assert len(cases)==len(set(hashes))==172 and not set(hashes)&observed.keys()
    atomic_json(frozen/'observed-input-index.json',observed);folder=study.OUT/'validation-r2';folder.mkdir()
    atomic_json(folder/'plan.json',dict(created=study.now(),cases=cases,expected_runs=344,input_sha256=hashes,
        freeze_sha256=sha(frozen/'selection.json'),all_inputs_distinct_from_observed=True,observed_unique_inputs=len(observed),round=2))
    jobs=common.jobs_for(folder,cases,[(chosen['candidate_id'],chosen)]);jobs+=study.jobs_for(folder,cases,[('baseline',-1,{})]);random.Random(233021).shuffle(jobs)
    rs=evaluator.execute(folder,jobs,MODULE,CLASS);study.assert_sources(version)
    rows=[r for r in rs if r['method']=='preview'];baseline=[r for r in rs if r['method']=='baseline']
    result=dict(runs=344,preview_cases=172,preview_passes=sum(r['passed'] for r in rows),preview_worst_nrmse=max(r['nrmse'] for r in rows),
        preview_worst_variation=max(r['input_variation_rate'] for r in rows),baseline_passes=sum(r['passed'] for r in baseline),
        all_source_hashes_match=True,frozen_selection_sha256=sha(frozen/'selection.json'),round=2,
        conclusion='passed_all_finite_fresh_cases' if all(r['passed'] for r in rows) else 'failed_fresh_cases_no_retuning_on_this_set')
    atomic_json(folder/'summary.json',result);print('VALIDATION-R2',json.dumps(result),flush=True)
def long():
    freeze=study.read(study.OUT/'frozen-r2/selection.json');version=freeze['source_sha256'];study.assert_sources(version)
    chosen=freeze['chosen'];folder=study.OUT/'long-r2'
    if folder.exists():raise FileExistsError(folder)
    folder.mkdir();cases=[]
    import itertools
    for i,(m,d,a) in enumerate(itertools.product((.5,1.8),(0.,.1),(-2.,2.))):cases.append(dict(family='long_pulse',config=study.case(m,d,a,7.8,2.4,235001+i,120.)))
    for i,(m,d) in enumerate(itertools.product((.5,1.8),(0.,.1))):cases.append(dict(family='long_no_load',config=study.case(m,d,0.,1.2,.6,235101+i,120.)))
    atomic_json(folder/'plan.json',dict(created=study.now(),cases=cases,expected_runs=12,tail_window_s=[110,120],tail_error_limit=.01,
        frozen_selection_sha256=sha(study.OUT/'frozen-r2/selection.json'),round=2))
    rs=evaluator.execute(folder,common.jobs_for(folder,cases,[(chosen['candidate_id'],chosen)]),MODULE,CLASS);study.assert_sources(version)
    atomic_json(folder/'summary.json',dict(runs=12,recovery_passes=sum(r['long_recovery_passed'] for r in rs),worst_tail_error=max(r['tail_max_error'] for r in rs),
        full_120s_nrmse_is_not_the_12s_target=True,all_source_hashes_match=True,round=2))
if __name__=='__main__':{'validate':validate,'long':long}[sys.argv[1]]()
