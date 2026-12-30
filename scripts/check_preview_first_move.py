"""Two software feedbacks and independent sampled current-move epigraph checks."""
import csv,json
from pathlib import Path
import numpy as np
from preview_first_move_l1_mpc import PreviewFirstMoveL1MPC
import study_preview_tenth_second as study
from controlstresslab.experiment import atomic_json,sha
from audit_preview_tenth_second import forecast
from audit_preview_convex import first_move_epigraph
def rows(p):
    with p.open(encoding='utf-8') as f:return list(csv.DictReader(f))
def main():
    out=study.ROOT/'outputs/preview-first-move-software-2026-11-03'
    if out.exists():raise FileExistsError(out)
    out.mkdir();version={p.relative_to(study.ROOT).as_posix():sha(p) for p in (Path(__file__),study.ROOT/'scripts/preview_first_move_l1_mpc.py')}
    atomic_json(out/'source-sha256.json',version)
    for name in version:
        target=out/'source'/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((study.ROOT/name).read_bytes())
    oldout=study.OUT;oldclass=study.PreviewFastPulseMPC;study.OUT=out;study.PreviewFastPulseMPC=PreviewFirstMoveL1MPC;results=[];checks=[]
    try:
        for i,amp in enumerate((-2.,2.)):
            folder=out/f'case-{i}';r=study.worker(dict(folder=str(folder),config=study.case(1.15,.1,amp,1.2,.6,252001,4.),family='software_causal_pair',
                candidate_id=0,case_index=i,method='preview',parameters=dict(first_move_l1=.0001,quiet_floor=.0012,excursion_span=.01,
                    likelihood_power=2.,no_pulse_prior=.1,history_window_s=2.4,solver='bvls',solver_iterations=200)))
            results.append(r);raw=rows(folder/'trace.csv');log=rows(folder/'observer.csv');ctl=r['controller'];count=0;worst=0.
            for k,v in enumerate(log):
                if not v.get('first_move_primal'):continue
                state=np.array([float(v[t]) for t in ('estimated_output','estimated_velocity','estimated_disturbance')]);f,g=forecast(float(v['estimated_mass']))
                future=k+np.arange(1,81);ref=np.array([float(raw[min(j,200)]['reference']) for j in future]);q=(future*.02>=.5-1e-12).astype(float)
                diff=np.eye(80)-np.eye(80,k=-1);target=np.r_[float(raw[k-1]['applied_input']) if k else 0.,np.zeros(79)];weight=float(v['effective_move_weight'])
                h=g.T@(q[:,None]*g)+weight*(diff.T@diff)+ctl['input_weight']*np.eye(80)
                linear=g.T@(q*(f@state-ref))-weight*diff.T@target-ctl['input_weight']*(4*ref-state[2])
                value=first_move_epigraph(v,ctl,h,linear,target[0],float(raw[k]['requested_input']));count+=1;worst=max(worst,value)
            checks.append(dict(sampled_QPs=count,max_independent_KKT=worst));print(i,checks[-1],r['solver_unsuccessful_steps'],flush=True)
        for a,b in zip(rows(out/'case-0/trace.csv'),rows(out/'case-1/trace.csv')):
            if float(a['time_s'])<1.32-1e-12:assert a['requested_input']==b['requested_input']
        atomic_json(out/'receipt.json',dict(passed=all(r['solver_unsuccessful_steps']==0 and r['maximum_projected_gradient']<=1e-7 for r in results),
            software_feedback_runs=2,checks=checks,results=results,source_sha256=version))
    finally:study.OUT=oldout;study.PreviewFastPulseMPC=oldclass
if __name__=='__main__':main()
