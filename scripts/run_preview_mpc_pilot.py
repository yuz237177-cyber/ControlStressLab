"""Save every reference-only preview prototype run and its actual data."""
from copy import deepcopy
from dataclasses import asdict
import itertools,json,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from preview_bank_mpc import PreviewBankMPC
from controlstresslab.benchmark_design import controller_for
from controlstresslab.experiment import scenario_for,plant_for_config,atomic_json,sha
from controlstresslab.simulation import simulate
from controlstresslab.metrics import evaluate
from controlstresslab.cli import write_csv
from controlstresslab.coverage import COLUMN_MAP
from controlstresslab.tuning_protocol import input_payload
OUT=ROOT/'outputs/preview-mpc-pilot-2026-11-03'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def save_run(root,c,method,label):
    folder=root/label;folder.mkdir();s=scenario_for(c)
    controller=PreviewBankMPC([s.reference.at(k*s.dt_s) for k in range(round(s.duration_s/s.dt_s)+1)]) if method=='preview_mpc' else controller_for('PID_aw',c['controllers'][1]['parameters'])
    t=time.perf_counter();r=simulate(plant_for_config(c),controller,s);elapsed=time.perf_counter()-t;m=evaluate(r)
    atomic_json(folder/'config.json',c);atomic_json(folder/'input.json',input_payload(c));write_csv(folder/'trace.csv',[{new:row[old] for new,old in COLUMN_MAP.items()} for row in r.rows])
    if hasattr(controller,'_observer_log'):write_csv(folder/'observer.csv',controller._observer_log)
    record=dict(label=label,method=method,status=r.status,reason=r.reason,controller=r.controller,plant=r.plant,scenario=asdict(s),metrics=m,
        nrmse=None if m['rmse_rad_s'] is None else m['rmse_rad_s']/.5,execution_seconds=elapsed,
        solver_unsuccessful_steps=sum(not x['solver_success'] for x in controller._observer_log) if method=='preview_mpc' else None,
        mass_estimate=controller._observer_log[-1]['estimated_mass'] if method=='preview_mpc' else None,
        bound_occupancy=sum(row['interval_s'] for row in r.rows if row['interval_s']>0 and row['time_s']>=.5-1e-12 and abs(row['applied_V'])>=5.-1e-7)/11.5,
        trace_sha256=sha(folder/'trace.csv'))
    atomic_json(folder/'result.json',record);print(label,record['nrmse'],record['solver_unsuccessful_steps'],flush=True);return record
def main():
    if OUT.exists():raise FileExistsError(OUT)
    OUT.mkdir();base=read(ROOT/'configs/experiment-second-order-nominal.json')
    (OUT/'protocol.md').write_bytes((ROOT/'docs/PREVIEW_MPC_PILOT_PROTOCOL.md').read_bytes());(OUT/'runner-source.py').write_bytes(Path(__file__).read_bytes());(OUT/'controller-source.py').write_bytes(Path(__file__).with_name('preview_bank_mpc.py').read_bytes())
    atomic_json(OUT/'initial-interactive-smoke.json',dict(executed=True,seed=42,mass=.5,delay=.2,amplitude=2.,width=.6,start=1.2,
        nrmse=.07962540576449241,solver_unsuccessful_steps=550,full_raw_trace_was_not_exported_in_initial_smoke=True,replay_follows=True))
    smoke=deepcopy(base);smoke['plant']['mass_kg']=.5;smoke['conditions']['measurement_delay_s']=.2;smoke['disturbance'].update(amplitude=2.,start_s=1.2,pulse_width_s=.6)
    replay=save_run(OUT,smoke,'preview_mpc','smoke-replay');assert abs(replay['nrmse']-.07962540576449241)<1e-10
    cases=[]
    for mass,amplitude,width in itertools.product((.5,1.8),(-2.,2.),(.6,2.4)):
        c=deepcopy(base);c['plant']['mass_kg']=mass;c['conditions'].update(measurement_delay_s=.2,noise_std=.005,seed=212041);c['disturbance'].update(amplitude=amplitude,start_s=1.2,pulse_width_s=width)
        cases.append(c)
    atomic_json(OUT/'plan.json',dict(cases=cases,methods=['baseline','preview_mpc'],formal_pilot_runs=16,smoke_runs_including_replay=2))
    records=[]
    for index,c in enumerate(cases):
        for method in ('baseline','preview_mpc'):
            records.append(save_run(OUT,c,method,f'{method}-{index:02d}'));atomic_json(OUT/'results.json',records)
    atomic_json(OUT/'summary.json',dict(formal_pilot_runs=16,total_executions_including_initial_smoke_and_replay=18,
        baseline_passed=sum(r['nrmse']<=.05 for r in records if r['method']=='baseline'),preview_passed=sum(r['nrmse']<=.05 for r in records if r['method']=='preview_mpc'),
        preview_worst=max(r['nrmse'] for r in records if r['method']=='preview_mpc'),product_source_changed=False,not_a_frozen_validation=True))
if __name__=='__main__':main()
