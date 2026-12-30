"""Offline signal check, not a new controller or closed-loop evaluation."""
import csv,json,math
from pathlib import Path
import numpy as np
from scipy.signal import cont2discrete,dlsim
ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'outputs/pid-observer-reference-2026-11-02/joint_reference_followup/validation'
OUT=ROOT/'outputs/predictor-velocity-review-2026-11-02'
def main():
    if OUT.exists() and any(OUT.iterdir()):raise FileExistsError(OUT)
    OUT.mkdir(exist_ok=True);records=[r for r in json.loads((SOURCE/'results.json').read_text(encoding='utf-8')) if r['candidate_id']==1];out=[]
    for r in records:
        with (SOURCE/r['trace_file']).open(encoding='utf-8') as f:rows=list(csv.DictReader(f))
        with (SOURCE/r['observer_file']).open(encoding='utf-8') as f:obs=list(csv.DictReader(f))
        p=r['run_config']['plant'];dt=r['scenario']['dt_s'];m=p['mass_kg'];b=p['damping_N_s_m'];k=p['stiffness_N_m']
        system=cont2discrete((np.array([[0.,1.],[-k/m,-b/m]]),np.array([[0.],[1/m]]),np.eye(2),np.zeros((2,1))),dt)
        inputs=[float(x['applied_input'] or 0.)+float(x['disturbance']) for x in rows];states=dlsim(system,inputs,x0=[p['initial_output'],p['initial_velocity_m_s']])[2]
        alpha=math.exp(-dt/r['controller']['derivative_filter_s']);d=v=t=0.;last=None;ed=ev=0.;n=0
        for i,x in enumerate(obs):
            y=float(x['estimated_output']);d=alpha*d+(1-alpha)*(0. if last is None else (y-last)/dt);v=alpha*v+(1-alpha)*float(x['estimated_velocity']);t=alpha*t+(1-alpha)*states[i,1];last=y
            if float(rows[i]['time_s'])>=.5-1e-12:ed+=(d-t)**2;ev+=(v-t)**2;n+=1
        out.append(dict(case_id=r['case_id'],unmet=bool(r['issues']),finite_difference_mse=float(ed/n),observer_velocity_mse=float(ev/n)))
    cohorts={}
    for label,rs in (('all',out),('remaining',[r for r in out if r['unmet']])):
        cohorts[label]=dict(cases=len(rs),mean_finite_difference_mse=float(np.mean([r['finite_difference_mse'] for r in rs])),mean_observer_velocity_mse=float(np.mean([r['observer_velocity_mse'] for r in rs])),observer_better=sum(r['observer_velocity_mse']<r['finite_difference_mse'] for r in rs))
    result=dict(cohorts=cohorts,cases=out,scope='160 saved trajectories, offline physical state replay only; truth unavailable to controller; not new closed-loop runs')
    (OUT/'analysis.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');(OUT/'runner-source.py').write_bytes(Path(__file__).read_bytes());print(json.dumps(cohorts))
if __name__=='__main__':main()
