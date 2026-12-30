"""Second bounded pilot, preserving every new constrained-solver trajectory."""
from copy import deepcopy
import itertools,json,sys,time
from pathlib import Path
import run_preview_mpc_pilot as pilot
from preview_bank_mpc import PreviewBankMPC
from controlstresslab.experiment import scenario_for,plant_for_config,atomic_json,sha
from controlstresslab.simulation import simulate
from controlstresslab.metrics import evaluate
from controlstresslab.cli import write_csv
from controlstresslab.coverage import COLUMN_MAP
from controlstresslab.tuning_protocol import input_payload
ROOT=pilot.ROOT;OUT=ROOT/'outputs/preview-mpc-solver-2026-11-03'
def main():
    if OUT.exists():raise FileExistsError(OUT)
    OUT.mkdir();cases=pilot.read(ROOT/'outputs/preview-mpc-pilot-2026-11-03/plan.json')['cases']
    parameters=[dict(force_sigma=.5,move_weight=.0001,solver='bvls',solver_iterations=200)]
    parameters += [dict(force_sigma=q,move_weight=w,solver='bvls',solver_iterations=200) for q,w in itertools.product((.03,.1,.3),(.0003,.001,.003))]
    atomic_json(OUT/'plan.json',dict(cases=cases,candidates=parameters,expected_runs=80))
    (OUT/'protocol.md').write_bytes((ROOT/'docs/PREVIEW_MPC_SOLVER_PROTOCOL.md').read_bytes());(OUT/'runner-source.py').write_bytes(Path(__file__).read_bytes());(OUT/'controller-source.py').write_bytes(Path(__file__).with_name('preview_bank_mpc.py').read_bytes())
    records=[]
    for cid,p in enumerate(parameters):
        for index,c in enumerate(cases):
            folder=OUT/f'c{cid}_{index:02d}';folder.mkdir();s=scenario_for(c);controller=PreviewBankMPC([s.reference.at(k*s.dt_s) for k in range(601)],**p)
            started=time.perf_counter();r=simulate(plant_for_config(c),controller,s);m=evaluate(r);nrmse=None if m['rmse_rad_s'] is None else m['rmse_rad_s']/.5
            atomic_json(folder/'config.json',c);atomic_json(folder/'input.json',input_payload(c));write_csv(folder/'trace.csv',[{new:row[old] for new,old in COLUMN_MAP.items()} for row in r.rows]);write_csv(folder/'observer.csv',controller._observer_log)
            tv=m['input_total_variation_V'];variation=None if tv is None else tv/(5*11.5)
            record=dict(candidate_id=cid,case_index=index,parameters=p,config=c,controller=r.controller,status=r.status,reason=r.reason,nrmse=nrmse,metrics=m,input_variation_rate=variation,
                bound_occupancy=sum(row['interval_s'] for row in r.rows if row['interval_s']>0 and row['time_s']>=.5-1e-12 and abs(row['applied_V'])>=5.-1e-7)/11.5,
                solver_unsuccessful_steps=sum(not x['solver_success'] for x in controller._observer_log),maximum_projected_gradient=max(x['projected_gradient'] for x in controller._observer_log),
                estimated_mass=controller._observer_log[-1]['estimated_mass'],trace_file=f'{folder.name}/trace.csv',trace_sha256=sha(folder/'trace.csv'),seconds=time.perf_counter()-started)
            atomic_json(folder/'result.json',record);records.append(record);atomic_json(OUT/'results.json',records);print(cid,index,nrmse,variation,record['solver_unsuccessful_steps'],flush=True)
    scores=[]
    for cid,p in enumerate(parameters):
        rs=[r for r in records if r['candidate_id']==cid];scores.append(dict(candidate_id=cid,parameters=p,passes=sum(r['nrmse'] is not None and r['nrmse']<=.05 and r['input_variation_rate']<=2 and r['metrics']['saturation_fraction']<=.1 for r in rs),worst_nrmse=max(r['nrmse'] for r in rs)))
    atomic_json(OUT/'summary.json',dict(runs=80,candidates=scores,source_not_integrated=True));print(json.dumps(scores))
if __name__=='__main__':main()
