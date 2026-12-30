"""Independent analytic optima and same-information feedback checks for the new backend."""
from copy import deepcopy
import json,sys
from pathlib import Path
import numpy as np
from scipy import sparse
import clarabel
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from preview_tv_clarabel_mpc import PreviewTVClarabelMPC,settings
from controlstresslab.experiment import scenario_for,plant_for_config,atomic_json,sha
from controlstresslab.simulation import simulate
from controlstresslab.cli import write_csv
from controlstresslab.coverage import COLUMN_MAP
from controlstresslab.tuning_protocol import input_payload
OUT=ROOT/'outputs/preview-clarabel-software-2026-11-03'
def main():
    if OUT.exists():raise FileExistsError(OUT)
    OUT.mkdir();scalar=[]
    for target,weight,expected in ((2.,.2,1.9),(7.,.2,5.),(2.,6.,1.)):
        p=sparse.csc_matrix([[2.,0.],[0.,0.]]);a=sparse.csc_matrix([[1.,0.],[-1.,0.],[1.,-1.],[-1.,-1.]])
        q=np.array([-2*target,weight]);b=np.array([5.,5.,1.,-1.]);solver=clarabel.DefaultSolver(p,q,a,b,[clarabel.NonnegativeConeT(4)],settings());s=solver.solve()
        assert s.status==clarabel.SolverStatus.Solved and abs(s.x[0]-expected)<1e-7
        scalar.append(dict(target=target,weight=weight,expected=expected,primal=s.x,dual=s.z,status=str(s.status)))
    atomic_json(OUT/'scalar-checks.json',dict(passed=True,analytic_cases=3,cases=scalar))
    base=json.loads((ROOT/'configs/experiment-second-order-nominal.json').read_text(encoding='utf-8'));base['conditions'].update(duration_s=4.,measurement_delay_s=.1,seed=246001);base['plant']['mass_kg']=1.8
    runs=[];checks=[]
    for label,amp in (('negative',-2.),('positive',2.)):
        c=deepcopy(base);c['disturbance'].update(amplitude=amp,start_s=1.2,pulse_width_s=.6);s=scenario_for(c)
        ctl=PreviewTVClarabelMPC([s.reference.at(k*s.dt_s) for k in range(201)],history_window_s=2.4,l1_weight=.003,reference_reserve_offset=.008,solver='bvls',solver_iterations=200)
        run=simulate(plant_for_config(c),ctl,s);folder=OUT/label;folder.mkdir();atomic_json(folder/'config.json',c);atomic_json(folder/'input.json',input_payload(c));write_csv(folder/'trace.csv',[{a:r[b] for a,b in COLUMN_MAP.items()} for r in run.rows]);write_csv(folder/'observer.csv',ctl._observer_log);write_csv(folder/'pulse-fit.csv',ctl.pulse_log)
        bad=sum(not r['solver_success'] for r in ctl._observer_log);res=max(r['epigraph_KKT_residual'] for r in ctl._observer_log)
        atomic_json(folder/'check.json',dict(status=run.status,unsuccessful_steps=bad,maximum_KKT_residual=res));assert run.status=='completed' and bad==0 and res<=1e-7,(label,bad,res,run.reason)
        runs.append(run);checks.append(dict(label=label,maximum_KKT_residual=res))
    for a,b in zip(runs[0].rows,runs[1].rows):
        if a['time_s']<1.32-1e-12:assert a['command_V']==b['command_V']
    atomic_json(OUT/'receipt.json',dict(passed=True,feedback_executions=2,scalar_QPs=3,checks=checks));print(json.dumps(checks),flush=True)
if __name__=='__main__':main()
