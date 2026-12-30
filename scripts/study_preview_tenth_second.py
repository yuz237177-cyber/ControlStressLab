"""Predeclared development, immutable selection, fresh paired checks and long runs."""
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
import itertools, json, math, random, shutil, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from preview_fast_pulse_mpc import PreviewFastPulseMPC
from controlstresslab.experiment import scenario_for,plant_for_config,atomic_json,sha
from controlstresslab.simulation import simulate
from controlstresslab.metrics import evaluate
from controlstresslab.cli import write_csv
from controlstresslab.coverage import COLUMN_MAP
from controlstresslab.benchmark_design import controller_for
from controlstresslab.tuning_protocol import input_payload,digest

OUT=ROOT/'outputs/preview-tenth-second-2026-11-03'
PROTOCOL=ROOT/'docs/PREVIEW_TENTH_SECOND_PROTOCOL.md'
CANDIDATES=[dict(ridge=r,move_weight=w,start_penalty=0.,end_penalty=2.,solver='bvls',solver_iterations=200)
            for r,w in ((.25,1e-5),(.01,1e-6))]
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def now():return datetime.now(timezone.utc).isoformat()
def base():return read(ROOT/'configs/experiment-second-order-nominal.json')
def case(mass,delay,amplitude,start,width,seed,duration=12.):
    c=base();c['plant']['mass_kg']=mass
    c['conditions'].update(measurement_delay_s=delay,seed=seed,duration_s=duration,input_limit=5.,noise_std=.005)
    c['disturbance'].update(amplitude=amplitude,start_s=start,pulse_width_s=width)
    scenario_for(c)
    return c
def corners(seed):
    return [dict(family='corners',config=case(m,d,a,s,w,seed))
            for m,d,a,s,w in itertools.product((.5,1.8),(0.,.1),(-2.,2.),(1.2,7.8),(.6,2.4))]
def space_filling(n,seed,noise_start):
    rng=random.Random(seed);cols=[]
    for _ in range(5):
        values=[(k+rng.random())/n for k in range(n)];rng.shuffle(values);cols.append(values)
    rows=[]
    for i,values in enumerate(zip(*cols)):
        m,d,a,s,w=values
        c=case(.5+1.3*m,min(5,int(6*d))*.02,-2+4*a,round((1.2+6.6*s)/.02)*.02,
               round((.6+1.8*w)/.02)*.02,noise_start+i)
        rows.append(dict(family='interior',config=c))
    return rows
def development_cases():
    cases=corners(222001)+space_filling(32,222011,222101)
    for i,(m,d) in enumerate(itertools.product((.5,.93,1.37,1.8),(0.,.1))):
        cases.append(dict(family='no_load',config=case(m,d,0.,1.2,.6,222201+i)))
    for old in read(ROOT/'outputs/preview-mpc-pilot-2026-11-03/plan.json')['cases']:
        c=deepcopy(old);c['conditions']['measurement_delay_s']=.1
        cases.append(dict(family='observed_diagnostic',config=c))
    assert len(cases)==80
    return cases
def validation_cases():
    cases=[]
    for i,seed in enumerate(range(223101,223105)):
        cases+=space_filling(32,seed,224001+32*i)
    cases+=corners(223991)
    for i,(m,d) in enumerate(itertools.product((.5,1.15,1.8),(0.,.02,.06,.1))):
        cases.append(dict(family='no_load',config=case(m,d,0.,1.2,.6,224201+i)))
    assert len(cases)==172
    return cases
def long_cases():
    cases=[dict(family='long_pulse',config=case(m,d,a,7.8,2.4,225001+i,120.))
        for i,(m,d,a) in enumerate(itertools.product((.5,1.8),(0.,.1),(-2.,2.)))]
    cases += [dict(family='long_no_load',config=case(m,d,0.,1.2,.6,225101+i,120.))
        for i,(m,d) in enumerate(itertools.product((.5,1.8),(0.,.1)))]
    return cases
def sources():
    files=list((ROOT/'src/controlstresslab').glob('*.py'))
    files += [Path(__file__),PROTOCOL,ROOT/'configs/experiment-second-order-nominal.json']
    files += [ROOT/'scripts'/n for n in ('preview_bank_mpc.py','preview_pulse_mpc.py','preview_fast_pulse_mpc.py')]
    return {p.relative_to(ROOT).as_posix():sha(p) for p in files}
def assert_sources(expected):
    for name,h in expected.items():assert sha(ROOT/name)==h,name
def performance_pass(r):
    return (r['status']=='completed' and r['nrmse'] is not None and r['nrmse']<=.05 and
        r['input_variation_rate']<=2. and r['metrics']['saturation_fraction']<=.1 and
        r['solver_unsuccessful_steps']==0 and r['maximum_projected_gradient']<=1e-7)
def worker(job):
    folder=Path(job['folder']);folder.mkdir()
    c=job['config'];s=scenario_for(c);n=round(s.duration_s/s.dt_s)
    controller=(PreviewFastPulseMPC([s.reference.at(k*s.dt_s) for k in range(n+1)],**job['parameters'])
        if job['method']=='preview' else controller_for('PID_aw',c['controllers'][1]['parameters']))
    started=time.perf_counter();r=simulate(plant_for_config(c),controller,s);metrics=evaluate(r)
    atomic_json(folder/'config.json',c);payload=input_payload(c);atomic_json(folder/'input.json',payload)
    write_csv(folder/'trace.csv',[{a:row[b] for a,b in COLUMN_MAP.items()} for row in r.rows])
    log=getattr(controller,'_observer_log',[])
    if log:write_csv(folder/'observer.csv',log)
    if hasattr(controller,'pulse_log'):write_csv(folder/'pulse-fit.csv',controller.pulse_log)
    span=s.duration_s-.5;tv=metrics['input_total_variation_V']
    tail=[abs(v['reference_rad_s']-v['true_output_rad_s']) for v in r.rows if v['time_s']>=s.duration_s-10-1e-12]
    result=dict(candidate_id=job['candidate_id'],case_index=job['case_index'],method=job['method'],family=job['family'],
        parameters=job['parameters'],status=r.status,reason=r.reason,nrmse=None if metrics['rmse_rad_s'] is None else metrics['rmse_rad_s']/.5,
        metrics=metrics,input_variation_rate=None if tv is None else tv/(5*span),controller=r.controller,
        solver_unsuccessful_steps=sum(not v['solver_success'] for v in log) if job['method']=='preview' else 0,
        maximum_projected_gradient=max((v.get('projected_gradient',0.) for v in log),default=0.) if job['method']=='preview' else 0.,
        bound_occupancy=sum(v['interval_s'] for v in r.rows if v['interval_s']>0 and v['time_s']>=.5-1e-12 and abs(v['applied_V'])>=5-1e-8)/span,
        estimated_mass=log[-1].get('estimated_mass') if log else None,tail_max_error=max(tail,default=None),
        input_sha256=digest(payload),trace_sha256=sha(folder/'trace.csv'),
        trace_file=(folder/'trace.csv').relative_to(OUT).as_posix(),seconds=time.perf_counter()-started)
    result['passed']=performance_pass(result)
    result['long_recovery_passed']=r.status=='completed' and result['tail_max_error'] is not None and result['tail_max_error']<=.01
    atomic_json(folder/'result.json',result)
    return result
def execute(folder,jobs):
    assert len({j['folder'] for j in jobs})==len(jobs)
    records=[]
    with ProcessPoolExecutor(max_workers=4) as pool:
        for record in pool.map(worker,jobs,chunksize=1):
            records.append(record);atomic_json(folder/'results.json',records)
            if len(records)%8==0 or len(records)==len(jobs):
                print(folder.name,len(records),'/',len(jobs),'failed',sum(not r['passed'] for r in records),
                      'worst',max((r['nrmse'] for r in records if r['nrmse'] is not None),default=None),flush=True)
    return records
def jobs_for(folder,cases,methods):
    jobs=[]
    for method,cid,p in methods:
        for i,item in enumerate(cases):
            jobs.append(dict(folder=str(folder/f'{method}-c{cid}-{i:03d}'),config=item['config'],family=item['family'],
                method=method,candidate_id=cid,parameters=p,case_index=i))
    return jobs
def develop():
    if OUT.exists():raise FileExistsError(OUT)
    assert read(ROOT/'outputs/preview-fast-equivalence-2026-11-03/receipt.json')['passed']
    OUT.mkdir();folder=OUT/'development';folder.mkdir();cases=development_cases();version=sources()
    atomic_json(OUT/'protocol-target.json',read(ROOT/'docs/FIVE_PERCENT_TARGET.json'))
    (OUT/'protocol.md').write_bytes(PROTOCOL.read_bytes())
    for name in version:
        dest=OUT/'source'/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes((ROOT/name).read_bytes())
    atomic_json(OUT/'source-sha256.json',version)
    jobs=jobs_for(folder,cases,[('preview',i,p) for i,p in enumerate(CANDIDATES)])
    random.Random(222021).shuffle(jobs)
    atomic_json(folder/'plan.json',dict(created=now(),cases=cases,candidates=CANDIDATES,expected_runs=160,
        order=[Path(j['folder']).name for j in jobs],source_sha256=version,selection='All 80 pass, then worst NRMSE / worst action / id'))
    records=execute(folder,jobs);scores=[]
    for cid,p in enumerate(CANDIDATES):
        rows=[r for r in records if r['candidate_id']==cid]
        scores.append(dict(candidate_id=cid,parameters=p,passes=sum(r['passed'] for r in rows),cases=len(rows),
            worst_nrmse=max(r['nrmse'] if r['nrmse'] is not None else math.inf for r in rows),
            worst_variation=max(r['input_variation_rate'] if r['input_variation_rate'] is not None else math.inf for r in rows)))
    assert_sources(version)
    atomic_json(folder/'summary.json',dict(runs=len(records),candidates=scores,all_source_hashes_match=True))
    print(json.dumps(scores),flush=True)
def previous_inputs():
    observed={};candidates=list((ROOT/'outputs').rglob('input.json'))
    for folder in (ROOT/'outputs').rglob('inputs'):
        if folder.is_dir():candidates.extend(folder.glob('*.json'))
    for p in sorted(set(candidates)):
        if OUT in p.parents:continue
        value=read(p);payload=value.get('payload',value)
        if isinstance(payload,dict) and {'noise','reference','disturbance','plant','model'}<=payload.keys():
            observed.setdefault(digest(payload),p.relative_to(ROOT).as_posix())
    for item in read(OUT/'development/plan.json')['cases']:
        observed.setdefault(digest(input_payload(item['config'])),'current-development')
    return observed
def validate():
    assert (OUT/'development/summary.json').exists()
    if (OUT/'frozen').exists():raise FileExistsError(OUT/'frozen')
    version=read(OUT/'source-sha256.json');assert_sources(version)
    summary=read(OUT/'development/summary.json');eligible=[c for c in summary['candidates'] if c['passes']==c['cases']==80]
    if not eligible:
        print('No candidate passed development. Fresh validation NOT started.',flush=True);return
    chosen=min(eligible,key=lambda c:(c['worst_nrmse'],c['worst_variation'],c['candidate_id']))
    frozen=OUT/'frozen';frozen.mkdir();freeze=dict(created=now(),chosen=chosen,source_sha256=version,
        development_results_sha256=sha(OUT/'development/results.json'),development_summary_sha256=sha(OUT/'development/summary.json'),
        unseen_design_not_generated_yet=True,reference_only_preview=True,disturbance_preview=False)
    atomic_json(frozen/'selection.json',freeze)
    shutil.copytree(OUT/'source',frozen/'source')
    print('FROZEN',json.dumps(chosen),flush=True)
    cases=validation_cases();observed=previous_inputs();hashes=[digest(input_payload(item['config'])) for item in cases]
    assert len(set(hashes))==172 and not set(hashes)&observed.keys()
    atomic_json(frozen/'observed-input-index.json',observed)
    folder=OUT/'validation';folder.mkdir()
    atomic_json(folder/'plan.json',dict(created=now(),cases=cases,expected_runs=344,input_sha256=hashes,
        freeze_sha256=sha(frozen/'selection.json'),all_inputs_distinct_from_observed=True,observed_unique_inputs=len(observed)))
    jobs=jobs_for(folder,cases,[('baseline',-1,{}),('preview',chosen['candidate_id'],chosen['parameters'])]);random.Random(223021).shuffle(jobs)
    records=execute(folder,jobs);assert_sources(version)
    rows=[r for r in records if r['method']=='preview'];baselines=[r for r in records if r['method']=='baseline']
    result=dict(runs=len(records),preview_cases=len(rows),preview_passes=sum(r['passed'] for r in rows),
        preview_worst_nrmse=max(r['nrmse'] for r in rows),preview_worst_variation=max(r['input_variation_rate'] for r in rows),
        baseline_passes=sum(r['passed'] for r in baselines),all_source_hashes_match=True,frozen_selection_sha256=sha(frozen/'selection.json'),
        conclusion='passed_all_finite_fresh_cases' if all(r['passed'] for r in rows) else 'failed_fresh_cases_no_retuning_on_this_set')
    atomic_json(folder/'summary.json',result);print(json.dumps(result),flush=True)
def long():
    if (OUT/'long').exists():raise FileExistsError(OUT/'long')
    chosen=read(OUT/'frozen/selection.json')['chosen'];version=read(OUT/'source-sha256.json');assert_sources(version)
    cases=long_cases();folder=OUT/'long';folder.mkdir()
    atomic_json(folder/'plan.json',dict(created=now(),cases=cases,expected_runs=12,tail_window_s=[110.,120.],tail_error_limit=.01,
        frozen_selection_sha256=sha(OUT/'frozen/selection.json')))
    records=execute(folder,jobs_for(folder,cases,[('preview',chosen['candidate_id'],chosen['parameters'])]));assert_sources(version)
    atomic_json(folder/'summary.json',dict(runs=12,recovery_passes=sum(r['long_recovery_passed'] for r in records),
        worst_tail_error=max(r['tail_max_error'] for r in records),full_120s_nrmse_is_not_the_12s_target=True,all_source_hashes_match=True))
if __name__=='__main__':
    {'develop':develop,'validate':validate,'long':long}[sys.argv[1]]()
