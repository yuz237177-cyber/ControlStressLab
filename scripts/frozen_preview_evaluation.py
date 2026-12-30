"""Common isolated worker and freeze-before-fresh evaluation for research controllers."""
from concurrent.futures import ProcessPoolExecutor
import importlib,json,random,shutil
from pathlib import Path
import study_preview_tenth_second as study
import study_preview_weighted as common
from controlstresslab.experiment import atomic_json,sha
from controlstresslab.tuning_protocol import input_payload,digest
def worker(job):
    old=study.PreviewFastPulseMPC
    try:
        if job['method']=='preview':study.PreviewFastPulseMPC=getattr(importlib.import_module(job['factory_module']),job['factory_class'])
        return study.worker(job)
    finally:study.PreviewFastPulseMPC=old
def execute(folder,jobs,module,cls):
    records=[];assert len({j['folder'] for j in jobs})==len(jobs)
    for j in jobs:j.update(factory_module=module,factory_class=cls)
    with ProcessPoolExecutor(max_workers=4) as pool:
        for r in pool.map(worker,jobs,chunksize=1):
            records.append(r);atomic_json(folder/'results.json',records)
            if len(records)%32==0 or len(records)==len(jobs):print(folder.parent.name,folder.name,len(records),'/',len(jobs),'fails',sum(not x['passed'] for x in records),flush=True)
    return records
def validate(selection_file,module,cls):
    selection=study.read(selection_file);assert selection['eligible']
    phase=selection_file.parent;assert study.read(phase/'full/independent-raw-audit.json')['passed']
    version=selection['source_sha256'];study.assert_sources(version);chosen=selection['chosen'];frozen=study.OUT/'frozen'
    if frozen.exists():raise FileExistsError(frozen)
    frozen.mkdir();atomic_json(frozen/'selection.json',dict(created=study.now(),chosen=chosen,source_sha256=version,
        factory_module=module,factory_class=cls,development_selection_sha256=sha(selection_file),
        development_results_sha256=selection['full_results_sha256'],unseen_design_not_generated_yet=True))
    shutil.copytree(phase/'source',frozen/'source');print('FROZEN',json.dumps(chosen),flush=True)
    cases=study.validation_cases();observed=study.previous_inputs();hashes=[digest(input_payload(c['config'])) for c in cases]
    assert len(set(hashes))==172 and not set(hashes)&observed.keys()
    atomic_json(frozen/'observed-input-index.json',observed);folder=study.OUT/'validation';folder.mkdir()
    atomic_json(folder/'plan.json',dict(created=study.now(),cases=cases,expected_runs=344,input_sha256=hashes,
        freeze_sha256=sha(frozen/'selection.json'),all_inputs_distinct_from_observed=True,observed_unique_inputs=len(observed)))
    jobs=common.jobs_for(folder,cases,[(chosen['candidate_id'],chosen)]);jobs+=study.jobs_for(folder,cases,[('baseline',-1,{})]);random.Random(223021).shuffle(jobs)
    rs=execute(folder,jobs,module,cls);study.assert_sources(version)
    rows=[r for r in rs if r['method']=='preview'];base=[r for r in rs if r['method']=='baseline']
    summary=dict(runs=344,preview_cases=172,preview_passes=sum(r['passed'] for r in rows),preview_worst_nrmse=max(r['nrmse'] for r in rows),
        preview_worst_variation=max(r['input_variation_rate'] for r in rows),baseline_passes=sum(r['passed'] for r in base),
        all_source_hashes_match=True,frozen_selection_sha256=sha(frozen/'selection.json'),
        conclusion='passed_all_finite_fresh_cases' if all(r['passed'] for r in rows) else 'failed_fresh_cases_no_retuning_on_this_set')
    atomic_json(folder/'summary.json',summary);print('VALIDATION',json.dumps(summary),flush=True)
def long(module,cls):
    freeze=study.read(study.OUT/'frozen/selection.json');chosen=freeze['chosen'];version=freeze['source_sha256'];study.assert_sources(version)
    folder=study.OUT/'long'
    if folder.exists():raise FileExistsError(folder)
    folder.mkdir();cases=study.long_cases()
    atomic_json(folder/'plan.json',dict(created=study.now(),cases=cases,expected_runs=12,tail_window_s=[110,120],tail_error_limit=.01,
        frozen_selection_sha256=sha(study.OUT/'frozen/selection.json')))
    rs=execute(folder,common.jobs_for(folder,cases,[(chosen['candidate_id'],chosen)]),module,cls);study.assert_sources(version)
    atomic_json(folder/'summary.json',dict(runs=12,recovery_passes=sum(r['long_recovery_passed'] for r in rs),
        worst_tail_error=max(r['tail_max_error'] for r in rs),full_120s_nrmse_is_not_the_12s_target=True,all_source_hashes_match=True))
