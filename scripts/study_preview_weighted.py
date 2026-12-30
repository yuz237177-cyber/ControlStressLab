"""Bounded adaptive-cost study, fixed-source freeze, and untouched fresh design."""
import itertools,json,random,shutil,sys
from pathlib import Path
import study_preview_tenth_second as study
from preview_fast_pulse_mpc import PreviewFastPulseMPC
from preview_evidence_weighted_mpc import PreviewEvidenceWeightedMPC
from controlstresslab.experiment import atomic_json,sha
from controlstresslab.tuning_protocol import digest,input_payload
from concurrent.futures import ProcessPoolExecutor
OUT=study.OUT/'weighted';PROTOCOL=study.ROOT/'docs/PREVIEW_TENTH_WEIGHTED_PROTOCOL.md'
COMMON=dict(ridge=.25,start_penalty=2.,end_penalty=2.,solver='bvls',solver_iterations=200)
PARAMETERS=[dict(controller_type='evidence_weighted',parameters=dict(COMMON,quiet_weight=q,evidence_scale=s,active_weight=1e-5))
    for q,s in itertools.product((.001,.002,.004),(4.,12.,36.))]
PARAMETERS += [dict(controller_type='fixed',parameters=dict(COMMON,move_weight=w)) for w in (.0006,.0008,.001)]
def worker(job):
    cls=PreviewEvidenceWeightedMPC if job['controller_type']=='evidence_weighted' else PreviewFastPulseMPC
    old=study.PreviewFastPulseMPC
    try:
        study.PreviewFastPulseMPC=cls
        return study.worker(job)
    finally:study.PreviewFastPulseMPC=old
def execute(folder,jobs):
    records=[];assert len({j['folder'] for j in jobs})==len(jobs)
    with ProcessPoolExecutor(max_workers=4) as pool:
        for r in pool.map(worker,jobs,chunksize=1):
            records.append(r);atomic_json(folder/'results.json',records)
            if len(records)%16==0 or len(records)==len(jobs):print(folder.parent.name,folder.name,len(records),'/',len(jobs),'fails',sum(not x['passed'] for x in records),flush=True)
    return records
def score(rs,cid,item):
    rows=[r for r in rs if r['candidate_id']==cid]
    return dict(candidate_id=cid,**item,passes=sum(r['passed'] for r in rows),cases=len(rows),
        worst_nrmse=max(r['nrmse'] if r['nrmse'] is not None else float('inf') for r in rows),
        worst_variation=max(r['input_variation_rate'] if r['input_variation_rate'] is not None else float('inf') for r in rows))
def jobs_for(folder,cases,specs,indices=None):
    jobs=[]
    for cid,item in specs:
        for i in (range(len(cases)) if indices is None else indices):
            c=cases[i];jobs.append(dict(folder=str(folder/f'preview-c{cid}-{i:03d}'),config=c['config'],family=c['family'],
                method='preview',candidate_id=cid,parameters=item['parameters'],case_index=i,controller_type=item['controller_type']))
    return jobs
def main():
    if OUT.exists():raise FileExistsError(OUT)
    assert not (study.OUT/'frozen').exists();OUT.mkdir()
    cases=study.read(study.OUT/'development/plan.json')['cases'];indices=study.read(study.OUT/'refinement/screening/plan.json')['case_indices']
    sources=study.read(study.OUT/'source-sha256.json');study.assert_sources(sources)
    for p in (Path(__file__),study.ROOT/'scripts/preview_evidence_weighted_mpc.py',PROTOCOL):sources[p.relative_to(study.ROOT).as_posix()]=sha(p)
    atomic_json(OUT/'source-sha256.json',sources);(OUT/'protocol.md').write_bytes(PROTOCOL.read_bytes())
    for name in sources:
        dest=OUT/'source'/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes((study.ROOT/name).read_bytes())
    screening=OUT/'screening';screening.mkdir();jobs=jobs_for(screening,cases,list(enumerate(PARAMETERS)),indices);random.Random(222051).shuffle(jobs)
    atomic_json(screening/'plan.json',dict(created=study.now(),case_indices=indices,candidates=PARAMETERS,expected_runs=288,source_sha256=sources))
    rs=execute(screening,jobs);scores=[score(rs,i,p) for i,p in enumerate(PARAMETERS)]
    selected=sorted(scores,key=lambda s:(-s['passes'],s['worst_nrmse'],s['worst_variation'],s['candidate_id']))[:3]
    atomic_json(screening/'summary.json',dict(runs=288,candidates=scores,selected_for_full_development=selected));print('SCREEN',json.dumps(scores),flush=True)
    full=OUT/'full';full.mkdir();atomic_json(full/'plan.json',dict(created=study.now(),cases=cases,candidates=selected,expected_runs=240,source_sha256=sources))
    jobs=jobs_for(full,cases,[(s['candidate_id'],s) for s in selected]);random.Random(222061).shuffle(jobs)
    rs=execute(full,jobs);scores=[score(rs,s['candidate_id'],{k:s[k] for k in ('controller_type','parameters')}) for s in selected]
    study.assert_sources(sources);atomic_json(full/'summary.json',dict(runs=240,candidates=scores,all_source_hashes_match=True))
    eligible=[s for s in scores if s['passes']==s['cases']==80]
    atomic_json(OUT/'selection.json',dict(eligible=bool(eligible),chosen=min(eligible,key=lambda s:(s['worst_nrmse'],s['worst_variation'],s['candidate_id'])) if eligible else None,
        created=study.now(),full_results_sha256=sha(full/'results.json'),source_sha256=sources))
    print('FULL',json.dumps(scores),flush=True)
def validate():
    selection=study.read(OUT/'selection.json');assert selection['eligible']
    sources=selection['source_sha256'];study.assert_sources(sources);chosen=selection['chosen'];frozen=study.OUT/'frozen'
    if frozen.exists():raise FileExistsError(frozen)
    frozen.mkdir();atomic_json(frozen/'selection.json',dict(created=study.now(),chosen=chosen,source_sha256=sources,
        development_selection_sha256=sha(OUT/'selection.json'),development_results_sha256=selection['full_results_sha256'],unseen_design_not_generated_yet=True))
    shutil.copytree(OUT/'source',frozen/'source');print('FROZEN',json.dumps(chosen),flush=True)
    cases=study.validation_cases();observed=study.previous_inputs();hashes=[digest(input_payload(c['config'])) for c in cases]
    assert len(set(hashes))==172 and not set(hashes)&observed.keys()
    atomic_json(frozen/'observed-input-index.json',observed);folder=study.OUT/'validation';folder.mkdir()
    atomic_json(folder/'plan.json',dict(created=study.now(),cases=cases,expected_runs=344,input_sha256=hashes,
        freeze_sha256=sha(frozen/'selection.json'),all_inputs_distinct_from_observed=True,observed_unique_inputs=len(observed)))
    jobs=jobs_for(folder,cases,[(chosen['candidate_id'],chosen)])
    baseline=study.jobs_for(folder,cases,[('baseline',-1,{})])
    for j in baseline:j['controller_type']='fixed'
    jobs+=baseline;random.Random(223021).shuffle(jobs);rs=execute(folder,jobs);study.assert_sources(sources)
    rows=[r for r in rs if r['method']=='preview'];base=[r for r in rs if r['method']=='baseline']
    result=dict(runs=344,preview_cases=172,preview_passes=sum(r['passed'] for r in rows),preview_worst_nrmse=max(r['nrmse'] for r in rows),
        preview_worst_variation=max(r['input_variation_rate'] for r in rows),baseline_passes=sum(r['passed'] for r in base),
        all_source_hashes_match=True,frozen_selection_sha256=sha(frozen/'selection.json'),
        conclusion='passed_all_finite_fresh_cases' if all(r['passed'] for r in rows) else 'failed_fresh_cases_no_retuning_on_this_set')
    atomic_json(folder/'summary.json',result);print('VALIDATION',json.dumps(result),flush=True)
def long():
    selection=study.read(study.OUT/'frozen/selection.json');chosen=selection['chosen'];sources=selection['source_sha256'];study.assert_sources(sources)
    folder=study.OUT/'long'
    if folder.exists():raise FileExistsError(folder)
    folder.mkdir();cases=study.long_cases()
    atomic_json(folder/'plan.json',dict(created=study.now(),cases=cases,expected_runs=12,tail_window_s=[110,120],tail_error_limit=.01,
        frozen_selection_sha256=sha(study.OUT/'frozen/selection.json')))
    rs=execute(folder,jobs_for(folder,cases,[(chosen['candidate_id'],chosen)]));study.assert_sources(sources)
    atomic_json(folder/'summary.json',dict(runs=12,recovery_passes=sum(r['long_recovery_passed'] for r in rs),
        worst_tail_error=max(r['tail_max_error'] for r in rs),full_120s_nrmse_is_not_the_12s_target=True,all_source_hashes_match=True))
if __name__=='__main__':{'develop':main,'validate':validate,'long':long}[sys.argv[1]]()
