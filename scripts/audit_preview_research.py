"""Independent raw metrics, physical replay, information flow and mass fitting."""
import csv,hashlib,json,math,random
from functools import lru_cache
from pathlib import Path
import numpy as np
from scipy.signal import cont2discrete,dlsim
from check_compensation_evidence import Oracle
ROOT=Path(__file__).resolve().parents[1]
FOLDERS=('preview-mpc-pilot','preview-mpc-solver','preview-pulse-pilot','preview-pulse-action','preview-reserve-pilot','preview-end-scenario','preview-capability-diagnosis')
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def csvrows(p):
    with p.open(encoding='utf-8') as f:return list(csv.DictReader(f))
@lru_cache(maxsize=128)
def physical(mass,dt):return cont2discrete((np.array([[0.,1.],[-4/mass,-.6/mass]]),np.array([[0.],[1/mass]]),np.eye(2),np.zeros((2,1))),dt)
@lru_cache(maxsize=4)
def bank(dt):
    systems=[physical(float(m),dt) for m in np.linspace(.5,1.8,53)]
    return np.array([s[0] for s in systems]),np.array([s[1][:,0] for s in systems])
def main():
    reports=[]
    for prefix in FOLDERS:
        root=ROOT/f'outputs/{prefix}-2026-11-03'
        if not (root/'summary.json').exists():continue
        target=root/'independent-raw-audit.json'
        if target.exists():
            old=read(target)
            for name,h in old['raw_sha256'].items():assert sha(root/name)==h
            reports.append(dict(folder=root.name,cached=True,records=old['records']));continue
        records=[];maximum=metric_error=mass_error=state_error=control_error=0.;causal={}
        for folder in sorted(p for p in root.iterdir() if p.is_dir() and (p/'result.json').exists()):
            r=read(folder/'result.json');c=read(folder/'config.json');inp=read(folder/'input.json');raw=csvrows(folder/'trace.csv');dt=inp['dt_s'];delay=round(inp['measurement_delay_s']/dt);limit=inp['input_limit'];n=len(raw)-1
            assert r['status']=='completed' and n==round(inp['duration_s']/dt)
            assert sha(folder/'trace.csv')==r['trace_sha256'];rng=random.Random(c['conditions']['seed'])
            assert all(math.isclose(v,rng.gauss(0,c['conditions']['noise_std']),abs_tol=1e-14) for v in inp['noise'])
            for k,row in enumerate(raw):
                assert float(row['reference'])==inp['reference'][k] and float(row['disturbance'])==inp['disturbance'][k]
                available=float(raw[k-delay]['output'])+inp['noise'][k-delay] if k>=delay else inp['plant']['initial_output']
                assert math.isclose(float(row['measurement']),available,abs_tol=1e-11)
                if k<n:assert math.isclose(float(row['applied_input']),np.clip(float(row['requested_input']),-limit,limit),abs_tol=1e-12)
            u=np.array([float(row['applied_input']) if row['applied_input'] else 0. for row in raw]);d=np.array(inp['disturbance']);system=physical(inp['plant']['mass_kg'],dt)
            states=dlsim(system,u+d,x0=[inp['plant']['initial_output'],inp['plant']['initial_velocity_m_s']])[1]
            delta=float(max(abs(states[:,0]-np.array([float(row['output']) for row in raw]))));maximum=max(maximum,delta);assert delta<1e-8
            window=[row for row in raw if float(row['time_s'])>=.5-1e-12 and float(row['interval_s'])>0];span=math.fsum(float(row['interval_s']) for row in window)
            rmse=math.sqrt(math.fsum((float(row['reference'])-float(row['output']))**2*float(row['interval_s']) for row in window)/span)
            tv=math.fsum(abs(float(b['applied_input'])-float(a['applied_input'])) for a,b in zip(window,window[1:]));sat=math.fsum(float(row['interval_s']) for row in window if abs(float(row['requested_input'])-float(row['applied_input']))>1e-10)/span
            for key,value in (('rmse_rad_s',rmse),('input_total_variation_V',tv),('saturation_fraction',sat)):
                error=abs(value-r['metrics'][key]);metric_error=max(metric_error,error);assert math.isclose(value,r['metrics'][key],abs_tol=1e-10,rel_tol=1e-10)
            assert math.isclose(rmse/.5,r['nrmse'],abs_tol=1e-11)
            if 'input_variation_rate' in r:assert math.isclose(tv/(limit*11.5),r['input_variation_rate'],abs_tol=1e-11)
            controller=r['controller'];log=csvrows(folder/'observer.csv')
            if 'reference_values' in controller:
                assert controller['reference_values']==inp['reference'] and not controller['true_mass_access'] and not controller['disturbance_preview']
                ads,bds=bank(dt);z=np.zeros((53,2));pred=[]
                for k in range(46):pred.append(z[:,0].copy());z=np.einsum('nij,nj->ni',ads,z)+bds*u[k]
                sse=np.zeros(53);idx=26;indices=[]
                for k in range(46):
                    if k>=delay:
                        sample=k-delay;sse+=(float(raw[k]['measurement'])-pred[sample])**2
                        if sample*dt>=.08-1e-12:idx=int(np.argmin(sse))
                    observed=float(log[k]['estimated_mass']);expected=float(np.linspace(.5,1.8,53)[idx]);mass_error=max(mass_error,abs(observed-expected));assert abs(observed-expected)<1e-10
                    indices.append(idx)
                assert all(float(v['estimated_mass'])==float(log[45]['estimated_mass']) for v in log[46:])
                if (folder/'pulse-fit.csv').exists():
                    fit=csvrows(folder/'pulse-fit.csv');mass=float(log[45]['estimated_mass']);sys=physical(mass,dt);nominal=dlsim(sys,u,x0=[0.,0.])[1]
                    step=dlsim(sys,np.ones(n+1),x0=[0.,0.])[1]
                    for k in range(46,n):
                        value=nominal[k].copy();pulse=fit[k];amplitude=float(pulse['estimated_amplitude']);force=0.
                        if pulse['estimated_onset_s']:
                            start=round(float(pulse['estimated_onset_s'])/dt);end=round(float(pulse['estimated_end_s'])/dt)
                            if k>=start:value+=amplitude*step[k-start]
                            if k>=end:value-=amplitude*step[k-end]
                            if start<=k<end:force=amplitude
                        error=max(abs(value[0]-float(log[k]['estimated_output'])),abs(value[1]-float(log[k]['estimated_velocity'])),abs(force-float(log[k]['estimated_disturbance'])))
                        state_error=max(state_error,error);assert error<1e-7,(folder.name,k,error)
                key=(r.get('candidate_id',r.get('method')),inp['plant']['mass_kg'],delay,limit,c['conditions']['seed'])
                causal.setdefault(key,{})[(c['disturbance']['amplitude'],c['disturbance']['pulse_width_s'])]=raw
            else:
                p={k:v for k,v in controller.items() if k not in ('type','params_recorded','sampling')};oracle=Oracle(p,dt,delay)
                for k,row in enumerate(raw[:-1]):
                    requested=oracle.request(float(row['reference']),float(row['measurement']));error=abs(requested-float(row['requested_input']));control_error=max(control_error,error);assert error<1e-7
                    oracle.requested=float(row['requested_input']);oracle.commit(float(row['applied_input']))
            records.append(r)
        pair_checks=0
        for key,cases in causal.items():
            delay=key[2]*.02
            for width in (.6,2.4):
                if (-2.,width) in cases and (2.,width) in cases:
                    for a,b in zip(cases[(-2.,width)],cases[(2.,width)]):
                        if float(a['time_s'])<1.2+delay+.02-1e-12:assert a['requested_input']==b['requested_input']
                    pair_checks+=1
            for amplitude in (-2.,2.):
                if (amplitude,.6) in cases and (amplitude,2.4) in cases:
                    for a,b in zip(cases[(amplitude,.6)],cases[(amplitude,2.4)]):
                        if float(a['time_s'])<1.8+delay+.02-1e-12:assert a['requested_input']==b['requested_input']
                    pair_checks+=1
        expected=read(root/'plan.json').get('expected_runs',read(root/'plan.json').get('formal_pilot_runs'))
        assert len(records)==expected+(1 if prefix=='preview-mpc-pilot' else 0)
        rawfiles=[p for p in root.rglob('*') if p.is_file() and p.name!='independent-raw-audit.json' and '__pycache__' not in p.parts]
        receipt=dict(passed=True,records=len(records),max_physical_replay_error=maximum,max_metric_error=metric_error,max_mass_selection_error=mass_error,max_pulse_estimate_kinematic_error=state_error,
            max_baseline_control_error=control_error,causal_prefix_pairs=pair_checks,raw_sha256={p.relative_to(root).as_posix():sha(p) for p in rawfiles},
            scope='Independent metrics, actuator, physical replay, input/noise, mass-fit and estimated-state kinematics, unknown sign/end prefix equality; not a stability certificate or target pass')
        target.write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8');reports.append({k:v for k,v in receipt.items() if k!='raw_sha256'});print(root.name,json.dumps(reports[-1]),flush=True)
    print(json.dumps(dict(phases=len(reports),records=sum(r['records'] for r in reports))))
if __name__=='__main__':main()
