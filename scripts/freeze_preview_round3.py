"""Freeze only fully qualified, audited development; generate fresh inputs afterwards."""
import itertools,json,random,shutil
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import study_preview_tenth_second as study
import study_preview_weighted as common
import frozen_preview_evaluation as evaluator
from controlstresslab.experiment import atomic_json,sha
from controlstresslab.tuning_protocol import digest,input_payload
PHASES={
    'tv-backend':('preview_tv_clarabel_mpc','PreviewTVClarabelMPC'),
    'force-tv-mhe':('preview_force_tv_mhe_mpc','PreviewForceTVMHEMPC'),
    'posterior':('preview_posterior_pulse_mpc','PreviewPosteriorPulseMPC'),
    'inertia-cost':('preview_inertia_cost_mpc','PreviewInertiaCostMPC'),
    'tempered':('preview_tempered_pulse_mpc','PreviewTemperedPulseMPC'),
    'scheduled-posterior':('preview_scheduled_posterior_mpc','PreviewScheduledPosteriorMPC'),
    'excursion-cost':('preview_excursion_cost_mpc','PreviewExcursionCostMPC'),
    'first-move-l1':('preview_first_move_l1_mpc','PreviewFirstMoveL1MPC'),
    'fixed-first-move':('preview_fixed_first_move_mpc','PreviewFixedFirstMoveMPC'),
    'evidence-tempered':('preview_evidence_tempered_mpc','PreviewEvidenceTemperedMPC'),
    'command-smoothing':('preview_smoothed_command_mpc','PreviewSmoothedCommandMPC'),
    'trend-tempered':('preview_trend_tempered_mpc','PreviewTrendTemperedMPC'),
    'onset-guard':('preview_onset_guard_mpc','PreviewOnsetGuardMPC')}
PROTOCOL=study.ROOT/'docs/PREVIEW_TENTH_FRESH_R3_PROTOCOL.md'


def evaluate(folder, jobs, module, cls):
    assert len({job['folder'] for job in jobs}) == len(jobs)
    for job in jobs:
        job.update(factory_module=module, factory_class=cls)
    records = []
    with ProcessPoolExecutor(max_workers=12) as pool:
        for record in pool.map(evaluator.worker, jobs, chunksize=1):
            records.append(record)
            if len(records) % 12 == 0 or len(records) == len(jobs):
                atomic_json(folder / 'results.json', records)
                print(folder.name, len(records), '/', len(jobs), flush=True)
    return records


def fresh_cases():
    cases=[]
    for i,seed in enumerate(range(243101,243105)):cases+=study.space_filling(32,seed,244001+32*i)
    cases+=study.corners(243991)
    cases += [dict(family='no_load',config=study.case(m,d,0.,1.2,.6,244201+i))
        for i,(m,d) in enumerate(itertools.product((.5,1.15,1.8),(0.,.02,.06,.1)))]
    assert len(cases)==172;return cases
def long_cases():
    cases=[dict(family='long_pulse',config=study.case(m,d,a,7.8,2.4,245001+i,120.))
        for i,(m,d,a) in enumerate(itertools.product((.5,1.8),(0.,.1),(-2.,2.)))]
    cases += [dict(family='long_no_load',config=study.case(m,d,0.,1.2,.6,245101+i,120.))
        for i,(m,d) in enumerate(itertools.product((.5,1.8),(0.,.1)))]
    return cases
def main():
    choices=[];selection_hashes={}
    for phase,(module,cls) in PHASES.items():
        folder=study.OUT/phase;selection=study.read(folder/'selection.json');selection_hashes[phase]=sha(folder/'selection.json')
        study.assert_sources(selection['source_sha256'])
        for stage in ('screening','full'):
            loc=folder/stage
            if (loc/'summary.json').exists():
                audit=study.read(loc/'independent-raw-audit.json');assert audit['passed']
                assert audit['records']==study.read(loc/'plan.json')['expected_runs']
        if selection['eligible']:
            for c in study.read(folder/'full/summary.json')['candidates']:
                if c['passes']==c['cases']==424:choices.append((phase,module,cls,c,selection))
    if not choices:
        print('No fully qualified audited development candidate. No freeze or fresh input generated.',flush=True);return
    phase,module,cls,chosen,selection=min(choices,key=lambda t:(t[3]['worst_nrmse'],t[3]['worst_variation'],t[0],t[3]['candidate_id']))
    frozen=study.OUT/'frozen-r3'
    if frozen.exists():raise FileExistsError(frozen)
    version=dict(selection['source_sha256'])
    for p in (Path(__file__),PROTOCOL):version[p.relative_to(study.ROOT).as_posix()]=sha(p)
    study.assert_sources(version);frozen.mkdir()
    atomic_json(frozen/'selection.json',dict(created=study.now(),round=3,chosen=chosen,phase=phase,factory_module=module,factory_class=cls,
        source_sha256=version,development_cases=424,development_results_sha256=selection['full_results_sha256'],
        development_selection_sha256=sha(study.OUT/phase/'selection.json'),all_compared_selection_sha256=selection_hashes,
        unseen_design_not_generated_yet=True,reference_only_preview=True,disturbance_preview=False,authorized_target_sha256=sha(study.ROOT/'docs/FIVE_PERCENT_TARGET.json')))
    for name in version:
        target=frozen/'source'/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((study.ROOT/name).read_bytes())
    (frozen/'authorized-target.json').write_bytes((study.ROOT/'docs/FIVE_PERCENT_TARGET.json').read_bytes())
    print('FROZEN',phase,json.dumps(chosen),flush=True)
    observed=study.previous_inputs()
    for p in sorted(study.OUT.rglob('input.json')):observed.setdefault(digest(study.read(p)),p.relative_to(study.ROOT).as_posix())
    atomic_json(frozen/'observed-input-index.json',observed)
    cases=fresh_cases();hashes=[digest(input_payload(c['config'])) for c in cases]
    assert len(set(hashes))==172 and not set(hashes)&observed.keys()
    folder=study.OUT/'validation-r3';folder.mkdir();freeze_hash=sha(frozen/'selection.json')
    atomic_json(folder/'plan.json',dict(created=study.now(),round=3,cases=cases,expected_runs=344,input_sha256=hashes,
        freeze_sha256=freeze_hash,all_inputs_distinct_from_observed=True,observed_unique_inputs=len(observed)))
    jobs=common.jobs_for(folder,cases,[(chosen['candidate_id'],chosen)])+study.jobs_for(folder,cases,[('baseline',-1,{})]);random.Random(243021).shuffle(jobs)
    rs=evaluate(folder,jobs,module,cls);study.assert_sources(version)
    preview=[r for r in rs if r['method']=='preview'];baseline=[r for r in rs if r['method']=='baseline']
    summary=dict(round=3,runs=344,preview_cases=172,preview_passes=sum(r['passed'] for r in preview),
        preview_worst_nrmse=max(r['nrmse'] for r in preview),preview_worst_variation=max(r['input_variation_rate'] for r in preview),
        baseline_passes=sum(r['passed'] for r in baseline),frozen_selection_sha256=freeze_hash,all_source_hashes_match=True,
        conclusion='passed_all_finite_fresh_cases' if all(r['passed'] for r in preview) else 'failed_fresh_cases_no_retuning_on_this_set')
    atomic_json(folder/'summary.json',summary);print('VALIDATION',json.dumps(summary),flush=True)
    folder=study.OUT/'long-r3';folder.mkdir();cases=long_cases()
    long_hashes=[digest(input_payload(c['config'])) for c in cases]
    assert len(set(long_hashes))==12 and not set(long_hashes)&(observed.keys()|set(hashes))
    atomic_json(folder/'plan.json',dict(created=study.now(),round=3,cases=cases,expected_runs=12,tail_window_s=[110,120],tail_error_limit=.01,
        frozen_selection_sha256=freeze_hash,input_sha256=long_hashes,all_inputs_distinct_from_observed=True))
    rs=evaluate(folder,common.jobs_for(folder,cases,[(chosen['candidate_id'],chosen)]),module,cls);study.assert_sources(version)
    summary=dict(round=3,runs=12,recovery_passes=sum(r['long_recovery_passed'] for r in rs),worst_tail_error=max(r['tail_max_error'] for r in rs),
        full_120s_nrmse_is_not_the_12s_target=True,all_source_hashes_match=True,frozen_selection_sha256=freeze_hash)
    atomic_json(folder/'summary.json',summary);print('LONG',json.dumps(summary),flush=True)
if __name__=='__main__':main()
