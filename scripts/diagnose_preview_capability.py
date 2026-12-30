"""Counterfactual capability comparisons; never mark the current task achieved."""
from copy import deepcopy
import itertools,json,time
from pathlib import Path
import run_preview_mpc_pilot as pilot
from preview_pulse_mpc import PreviewPulseMPC
from controlstresslab.experiment import scenario_for,plant_for_config,atomic_json,sha
from controlstresslab.simulation import simulate
from controlstresslab.metrics import evaluate
from controlstresslab.cli import write_csv
from controlstresslab.coverage import COLUMN_MAP
from controlstresslab.tuning_protocol import input_payload
ROOT=pilot.ROOT;OUT=ROOT/'outputs/preview-capability-diagnosis-2026-11-03'
def main():
    if OUT.exists():raise FileExistsError(OUT)
    OUT.mkdir();original=pilot.read(ROOT/'outputs/preview-mpc-pilot-2026-11-03/plan.json')['cases']
    specs=[dict(limit=u,delay=d,ridge=r,move_weight=w) for (u,d),(r,w) in itertools.product(((5.,.1),(8.,.2),(12.,.2)),((.25,1e-5),(.01,1e-6)))]
    atomic_json(OUT/'plan.json',dict(original_cases=original,candidates=specs,expected_runs=48,not_current_task=True))
    (OUT/'protocol.md').write_bytes((ROOT/'docs/PREVIEW_CAPABILITY_DIAGNOSIS_PROTOCOL.md').read_bytes());(OUT/'runner-source.py').write_bytes(Path(__file__).read_bytes())
    for name in ('preview_bank_mpc.py','preview_pulse_mpc.py'):(OUT/name).write_bytes(Path(__file__).with_name(name).read_bytes())
    records=[]
    for cid,p in enumerate(specs):
        for index,old in enumerate(original):
            c=deepcopy(old);c['conditions'].update(input_limit=p['limit'],measurement_delay_s=p['delay']);folder=OUT/f'c{cid}_{index:02d}';folder.mkdir();s=scenario_for(c)
            controller=PreviewPulseMPC([s.reference.at(k*s.dt_s) for k in range(601)],input_limit=p['limit'],ridge=p['ridge'],move_weight=p['move_weight'],solver='bvls',solver_iterations=200)
            start=time.perf_counter();r=simulate(plant_for_config(c),controller,s);m=evaluate(r);nrmse=None if m['rmse_rad_s'] is None else m['rmse_rad_s']/.5
            atomic_json(folder/'config.json',c);atomic_json(folder/'input.json',input_payload(c));write_csv(folder/'trace.csv',[{new:row[old] for new,old in COLUMN_MAP.items()} for row in r.rows]);write_csv(folder/'observer.csv',controller._observer_log);write_csv(folder/'pulse-fit.csv',controller.pulse_log)
            variation=None if m['input_total_variation_V'] is None else m['input_total_variation_V']/(p['limit']*11.5)
            record=dict(candidate_id=cid,case_index=index,parameters=p,config=c,controller=r.controller,status=r.status,reason=r.reason,nrmse=nrmse,metrics=m,input_variation_rate=variation,
                solver_unsuccessful_steps=sum(not x['solver_success'] for x in controller._observer_log),trace_file=f'{folder.name}/trace.csv',trace_sha256=sha(folder/'trace.csv'),seconds=time.perf_counter()-start,not_current_task=True)
            atomic_json(folder/'result.json',record);records.append(record);atomic_json(OUT/'results.json',records);print(cid,index,nrmse,variation,r.reason,flush=True)
    scores=[]
    for cid,p in enumerate(specs):
        rs=[r for r in records if r['candidate_id']==cid];scores.append(dict(candidate_id=cid,parameters=p,passes=sum(r['nrmse'] is not None and r['nrmse']<=.05 and r['input_variation_rate']<=2 and r['metrics']['saturation_fraction']<=.1 for r in rs),worst_nrmse=max(r['nrmse'] for r in rs if r['nrmse'] is not None)))
    atomic_json(OUT/'summary.json',dict(runs=48,candidates=scores,not_current_task=True,not_frozen_validation=True));print(json.dumps(scores))
if __name__=='__main__':main()
