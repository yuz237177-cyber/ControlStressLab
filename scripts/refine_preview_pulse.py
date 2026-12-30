"""A bounded history-fit pulse estimator pilot with complete raw evidence."""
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
ROOT=pilot.ROOT;OUT=ROOT/'outputs/preview-pulse-pilot-2026-11-03'
def run(out,protocol,parameters,source_path):
    global OUT
    OUT=out
    if OUT.exists():raise FileExistsError(OUT)
    OUT.mkdir();cases=pilot.read(ROOT/'outputs/preview-mpc-pilot-2026-11-03/plan.json')['cases']
    atomic_json(OUT/'plan.json',dict(cases=cases,candidates=parameters,expected_runs=len(parameters)*len(cases)))
    (OUT/'protocol.md').write_bytes(protocol.read_bytes());(OUT/'runner-source.py').write_bytes(Path(source_path).read_bytes())
    (OUT/'common-writer-source.py').write_bytes(Path(__file__).read_bytes())
    for name in ('preview_bank_mpc.py','preview_pulse_mpc.py'):(OUT/name).write_bytes(Path(__file__).with_name(name).read_bytes())
    records=[]
    for cid,p in enumerate(parameters):
        for index,c in enumerate(cases):
            folder=OUT/f'c{cid}_{index:02d}';folder.mkdir();s=scenario_for(c);controller=PreviewPulseMPC([s.reference.at(k*s.dt_s) for k in range(601)],**p)
            started=time.perf_counter();r=simulate(plant_for_config(c),controller,s);m=evaluate(r);nrmse=None if m['rmse_rad_s'] is None else m['rmse_rad_s']/.5
            atomic_json(folder/'config.json',c);atomic_json(folder/'input.json',input_payload(c));write_csv(folder/'trace.csv',[{new:row[old] for new,old in COLUMN_MAP.items()} for row in r.rows]);write_csv(folder/'observer.csv',controller._observer_log);write_csv(folder/'pulse-fit.csv',controller.pulse_log)
            variation=None if m['input_total_variation_V'] is None else m['input_total_variation_V']/(5*11.5)
            record=dict(candidate_id=cid,case_index=index,parameters=p,config=c,controller=r.controller,status=r.status,reason=r.reason,nrmse=nrmse,metrics=m,input_variation_rate=variation,
                bound_occupancy=sum(row['interval_s'] for row in r.rows if row['interval_s']>0 and row['time_s']>=.5-1e-12 and abs(row['applied_V'])>=5.-1e-7)/11.5,
                solver_unsuccessful_steps=sum(not x['solver_success'] for x in controller._observer_log),maximum_projected_gradient=max((x['projected_gradient'] for x in controller._observer_log),default=None),
                estimated_mass=controller._observer_log[-1]['estimated_mass'] if controller._observer_log else None,trace_file=f'{folder.name}/trace.csv',trace_sha256=sha(folder/'trace.csv'),seconds=time.perf_counter()-started)
            atomic_json(folder/'result.json',record);records.append(record);atomic_json(OUT/'results.json',records);print(cid,index,nrmse,variation,r.reason,flush=True)
    scores=[]
    for cid,p in enumerate(parameters):
        rs=[r for r in records if r['candidate_id']==cid];scores.append(dict(candidate_id=cid,parameters=p,passes=sum(r['nrmse'] is not None and r['nrmse']<=.05 and r['input_variation_rate']<=2 and r['metrics']['saturation_fraction']<=.1 for r in rs),worst_nrmse=max(r['nrmse'] for r in rs if r['nrmse'] is not None)))
    atomic_json(OUT/'summary.json',dict(runs=len(records),candidates=scores,source_not_integrated=True));print(json.dumps(scores))
def main():
    parameters=[dict(ridge=r,start_penalty=p,solver='bvls',solver_iterations=200) for r,p in itertools.product((.25,.75,2.),(0.,2.,6.))]
    run(OUT,ROOT/'docs/PREVIEW_PULSE_PROTOCOL.md',parameters,Path(__file__))
if __name__=='__main__':main()
