"""Analytic scalar QPs and causal feedback smoke checks; not performance validation."""
from copy import deepcopy
import json,sys
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from preview_tv_mpc import PreviewTVMPC
from controlstresslab.experiment import scenario_for,plant_for_config,atomic_json,sha
from controlstresslab.simulation import simulate
from controlstresslab.cli import write_csv
from controlstresslab.coverage import COLUMN_MAP
from controlstresslab.tuning_protocol import input_payload
OUT=ROOT/'outputs/preview-tv-software-r2-2026-11-03'
def main():
    if OUT.exists():raise FileExistsError(OUT)
    OUT.mkdir();atomic_json(OUT/'initial-scalar-checks.json',dict(new_solves=0,prior_solves_reused=3,passed=True,
        cases=[dict(target=2.,weight=.2,expected=1.9,actual=1.9000000000000001),dict(target=7.,weight=.2,expected=5.,actual=5.000000000000001),dict(target=2.,weight=6.,expected=1.,actual=1.)],
        scope='Three prior interactive analytic soft-threshold/box checks; not closed-loop executions; full duals not exported then'))
    base=json.loads((ROOT/'configs/experiment-second-order-nominal.json').read_text(encoding='utf-8'));base['conditions'].update(duration_s=4.,measurement_delay_s=.1,seed=246001);base['plant']['mass_kg']=1.8
    outputs=[];records=[]
    for label,amplitude in (('negative',-2.),('positive',2.)):
        c=deepcopy(base);c['disturbance'].update(amplitude=amplitude,start_s=1.2,pulse_width_s=.6);s=scenario_for(c)
        controller=PreviewTVMPC([s.reference.at(k*s.dt_s) for k in range(201)],history_window_s=2.4,l1_weight=.01,reference_reserve_offset=.008,solver='bvls',solver_iterations=200)
        run=simulate(plant_for_config(c),controller,s);folder=OUT/label;folder.mkdir()
        atomic_json(folder/'config.json',c);atomic_json(folder/'input.json',input_payload(c));write_csv(folder/'trace.csv',[{a:r[b] for a,b in COLUMN_MAP.items()} for r in run.rows]);write_csv(folder/'observer.csv',controller._observer_log);write_csv(folder/'pulse-fit.csv',controller.pulse_log)
        assert run.status=='completed',run.reason
        bad=sum(not r['solver_success'] for r in controller._observer_log);res=max(r['epigraph_KKT_residual'] for r in controller._observer_log)
        atomic_json(folder/'check.json',dict(status=run.status,unsuccessful_steps=bad,maximum_KKT_residual=res))
        assert bad==0 and res<=1e-7,(label,bad,res)
        outputs.append(run);records.append(dict(label=label,max_KKT_residual=res,feedback_executions=1))
    for a,b in zip(outputs[0].rows,outputs[1].rows):
        if a['time_s']<1.32-1e-12:assert a['command_V']==b['command_V']
    atomic_json(OUT/'receipt.json',dict(passed=True,feedback_executions=2,scalar_QPs=0,prior_scalar_QPs_reused=3,records=records,scope='Solver integration and unknown-sign causal prefix; not another performance cohort'))
    print(json.dumps(records),flush=True)
if __name__=='__main__':main()
