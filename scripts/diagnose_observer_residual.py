"""Blocked, predeclared residual diagnostics; no change to the active preset."""
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from controlstresslab import analysis_artifacts as artifacts
from controlstresslab.benchmark_design import controller_for
from controlstresslab.cli import write_csv
from controlstresslab.coverage import COLUMN_MAP,neutral_metrics
from controlstresslab.experiment import atomic_json,sha,scenario_for,plant_for_config,spec_for_config
from controlstresslab.simulation import simulate
from controlstresslab.tuning import source_snapshot
from controlstresslab.tuning_objectives import checks
from controlstresslab.tuning_protocol import input_payload,digest
import json

OUT=ROOT/'outputs/observer-residual-diagnosis-2026-11-02'
SOURCE=ROOT/'outputs/compensation-followup-2026-11-02/pid_dob_followup'
PROTOCOL=ROOT/'docs/OBSERVER_RESIDUAL_DIAGNOSIS_PROTOCOL.md'
TREATMENTS=('noise_off','pulse_off','both_off','delay_off','matched_nominal')
def read(p):return json.loads(p.read_text(encoding='utf-8'))

def prepare():
    if OUT.exists():raise FileExistsError(OUT)
    assert read(SOURCE/'decision.json')['approved']
    active=read(ROOT/'configs/active-second-order-observer.json')
    original=[r for r in read(SOURCE/'validation/results.json') if r['candidate_id']==1]
    assert len(original)==160 and sum(bool(r['issues']) for r in original)==53
    jobs=[]
    for r in original:
        for treatment in TREATMENTS:
            c=deepcopy(r['run_config'])
            if treatment in ('noise_off','both_off'):c['conditions']['noise_std']=0.
            if treatment in ('pulse_off','both_off'):c['disturbance']['amplitude']=0.
            if treatment=='delay_off':c['conditions']['measurement_delay_s']=0.
            if treatment=='matched_nominal':c['controllers'][1]['parameters']['nominal_mass']=c['plant']['mass_kg']
            case_id=f"{treatment}_{r['case_id']}"
            jobs.append(dict(case_id=case_id,original_case_id=r['case_id'],original_stimulus_sha256=r['stimulus_sha256'],
                             family=treatment,run_config=c,input_sha256=digest(input_payload(c)),
                             oracle_diagnostic=treatment=='matched_nominal',source_trace_sha256=r['trace_file_sha256']))
    OUT.mkdir();(OUT/'protocol.md').write_bytes(PROTOCOL.read_bytes());(OUT/'runner-source.py').write_bytes(Path(__file__).read_bytes())
    plan=dict(active=active,jobs=jobs,expected_new_runs=800,interval_budget=480000,source_folder=str(SOURCE.relative_to(ROOT)),
              source_results_sha256=sha(SOURCE/'validation/results.json'),source_checksums_sha256=sha(SOURCE/'validation/checksums.json'),
              source_selection_sha256=sha(SOURCE/'selection.json'),baseline_preset_sha256=sha(ROOT/'configs/active-second-order-observer.json'),
              protocol_sha256=sha(PROTOCOL),all_source_inputs_now_development=True)
    atomic_json(OUT/'plan.json',plan);return plan

def run(plan):
    config=dict(schema='observer-residual-diagnosis-1.0',active=plan['active'],protocol_sha256=plan['protocol_sha256'])
    folder,manifest=artifacts.begin(OUT/'counterfactuals',config['schema'],config,800)
    for name in ('inputs','runs','observer'):(folder/name).mkdir()
    atomic_json(folder/'config.json',config);source_snapshot(folder);records=[]
    try:
        for index,job in enumerate(plan['jobs']):
            c=job['run_config'];s=scenario_for(c);params=next(x['parameters'] for x in c['controllers'] if x['name']=='PID_aw')
            controller=controller_for('PID_aw',params);run=simulate(plant_for_config(c),controller,s)
            spec=dict(spec_for_config(c),scale=c['conditions']['reference_scale'],limit=s.voltage_limit)
            m=neutral_metrics(run,spec);m['input_variation_rate']=m['normalized_input_variation']/(s.duration_s-s.evaluation_start_s) if m['normalized_input_variation'] is not None else None
            input_file=f"inputs/{job['case_id']}.json";trace=f"runs/{job['case_id']}.csv";obs=f"observer/{job['case_id']}.csv"
            atomic_json(folder/input_file,dict(scenario=asdict(s),noise=s.noise_sequence(),payload=input_payload(c),units=spec['units']))
            write_csv(folder/trace,[{new:row[old] for new,old in COLUMN_MAP.items()} for row in run.rows]);write_csv(folder/obs,controller._observer_log)
            record=dict(case_id=job['case_id'],candidate_id=1,subset='diagnosis',method=job['family'],model_name='second_order',controller_name='PID_aw',
                        run_config=c,scenario=asdict(s),plant=run.plant,controller=run.controller,family=job['family'],
                        original_case_id=job['original_case_id'],original_stimulus_sha256=job['original_stimulus_sha256'],oracle_diagnostic=job['oracle_diagnostic'],
                        stimulus_sha256=job['input_sha256'],input_file=input_file,input_sha256=sha(folder/input_file),trace_file=trace,trace_file_sha256=sha(folder/trace),
                        observer_file=obs,metrics=m,issues=checks(m,plan['active']['thresholds']),reference_scale=spec['scale'],input_limit=s.voltage_limit,units=spec['units'])
            atomic_json(folder/f"runs/{job['case_id']}.json",record);records.append(record)
            artifacts.checkpoint(folder,manifest,records,sum(r['metrics']['status']!='completed' for r in records))
            if (index+1)%100==0:print('completed',index+1,'/800',flush=True)
        artifacts.finish(folder,manifest,records,sum(r['metrics']['status']!='completed' for r in records))
    except BaseException as exc:artifacts.interrupted(folder,manifest,records,0,exc);raise

if __name__=='__main__':run(prepare())
