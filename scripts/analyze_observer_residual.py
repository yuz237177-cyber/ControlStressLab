"""Decompose recorded time windows and summarize paired diagnostic interventions."""
import csv,json,math
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs/observer-residual-diagnosis-2026-11-02'
SOURCE=ROOT/'outputs/compensation-followup-2026-11-02/pid_dob_followup'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def trace(folder,r):
    with (folder/r['trace_file']).open(encoding='utf-8',newline='') as f:
        return [{k:float(v) if v else None for k,v in row.items() if k not in ('action_taken','transition_completed')} for row in csv.DictReader(f)]
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
def summarize(rs):
    return dict(n=len(rs),unmet=sum(bool(r['issues']) for r in rs),mean_nrmse=float(np.mean([r['metrics']['normalized_rmse'] for r in rs])),
                mean_action=float(np.mean([r['metrics']['input_variation_rate'] for r in rs])),
                saturation_violations=sum(any(x['metric']=='saturation_fraction' for x in r['issues']) for r in rs),
                action_violations=sum(any(x['metric']=='input_variation_rate' for x in r['issues']) for r in rs))

def main():
    if (OUT/'analysis.json').exists():raise FileExistsError(OUT/'analysis.json')
    assert read(OUT/'independent-audit.json')['passed'] and read(OUT/'design-audit.json')['passed']
    source=read(SOURCE/'validation/results.json');original=[r for r in source if r['candidate_id']==1]
    old={r['stimulus_sha256']:r for r in source if r['candidate_id']==0}
    interventions=read(OUT/'counterfactuals/results.json');lookup={(r['original_case_id'],r['family']):r for r in interventions}
    failed={r['case_id'] for r in original if r['issues']};regressed={r['case_id'] for r in original if r['issues'] and not old[r['stimulus_sha256']]['issues']}
    cases=[];maximum_prefix_error=0.;prefix_actions=0
    for r in original:
        rows=trace(SOURCE/'validation',r);eval_rows=[x for x in rows if x['time_s']>=r['scenario']['evaluation_start_s']-1e-12 and x['interval_s']>0]
        c=r['run_config'];start=c['disturbance']['start_s'];stop=start+c['disturbance']['pulse_width_s'];refstart=c['reference']['start_s'];dt=c['conditions']['dt_s']
        energy=sum((x['reference']-x['output'])**2*x['interval_s'] for x in eval_rows)
        parts={key:sum((x['reference']-x['output'])**2*x['interval_s'] for x in eval_rows if pred(x['time_s']))
               for key,pred in (('before_pulse',lambda t:t<start-1e-12),('during_pulse',lambda t:start-1e-12<=t<stop-1e-12),('after_pulse',lambda t:t>=stop-1e-12))}
        assert math.isclose(sum(parts.values()),energy,abs_tol=1e-12)
        early=sum((x['reference']-x['output'])**2*x['interval_s'] for x in eval_rows if refstart-1e-12<=x['time_s']<refstart+2-1e-12)
        with (SOURCE/'validation'/r['observer_file']).open(encoding='utf-8') as f:obs=list(csv.DictReader(f))
        indices=[i for i,x in enumerate(rows[:-1]) if x['time_s']>=r['scenario']['evaluation_start_s']-1e-12]
        prediction_rmse=math.sqrt(sum((float(obs[i]['estimated_output'])-rows[i]['output'])**2 for i in indices)/len(indices))
        sensor_rmse=math.sqrt(sum((rows[i]['measurement']-rows[i]['output'])**2 for i in indices)/len(indices))
        pulse_off=lookup[(r['case_id'],'pulse_off')];without=trace(OUT/'counterfactuals',pulse_off)
        first_arrival=start+c['conditions']['measurement_delay_s']+dt
        prefix=[i for i,x in enumerate(rows[:-1]) if x['time_s']<first_arrival-1e-12]
        prefix_difference=max(abs(rows[i]['requested_input']-without[i]['requested_input']) for i in prefix)
        assert prefix_difference<1e-11,(r['case_id'],prefix_difference)
        maximum_prefix_error=max(maximum_prefix_error,prefix_difference);prefix_actions+=len(prefix)
        first_change=next((x['time_s'] for x,y in zip(rows[:-1],without[:-1]) if abs(x['requested_input']-y['requested_input'])>1e-10),None)
        assert first_change is None or first_change>=first_arrival-1e-12
        blind=[i for i,x in enumerate(rows[:-1]) if start-1e-12<=x['time_s']<first_arrival-1e-12]
        max_blind_deviation=max(abs(rows[i]['output']-without[i]['output']) for i in blind)
        required=[c['plant']['stiffness_N_m']*x['reference']-x['disturbance'] for x in rows]
        headroom=c['conditions']['input_limit']-max(abs(v) for v in required)
        effects={t:lookup[(r['case_id'],t)]['metrics']['normalized_rmse'] for t in ('noise_off','pulse_off','both_off','delay_off','matched_nominal')}
        squared={k:v*v for k,v in effects.items()};q=r['metrics']['normalized_rmse']**2
        cases.append(dict(case_id=r['case_id'],family=r['family'],unmet=bool(r['issues']),regressed=r['case_id'] in regressed,
                          point=r['point'],nrmse=r['metrics']['normalized_rmse'],action=r['metrics']['input_variation_rate'],
                          saturation_fraction=r['metrics']['saturation_fraction'],error_energy_m2_s=energy,energy=parts,
                          energy_fraction={k:v/energy for k,v in parts.items()},reference_first_2s_fraction=early/energy,
                          prediction_rmse_m=prediction_rmse,available_sensor_rmse_m=sensor_rmse,
                          static_headroom_N=headroom,first_possible_pulse_information_s=first_arrival,first_request_change_s=first_change,
                          prefix_control_max_difference=prefix_difference,blind_max_output_deviation_m=max_blind_deviation,
                          intervention_nrmse=effects,normalized_mse_effects=dict(noise_at_pulse_on=q-squared['noise_off'],
                          pulse_at_noise_on=q-squared['pulse_off'],noise_pulse_interaction=q-squared['noise_off']-squared['pulse_off']+squared['both_off'])))
    cohort={}
    for label,ids in (('all_160',{r['case_id'] for r in original}),('remaining_53',failed),('regressed_2',regressed)):
        base=[r for r in original if r['case_id'] in ids];cs=[c for c in cases if c['case_id'] in ids]
        cohort[label]=dict(original=summarize(base),treatments={t:summarize([lookup[(r['case_id'],t)] for r in base]) for t in ('noise_off','pulse_off','both_off','delay_off','matched_nominal')},
                           pooled_energy_fraction={k:sum(c['energy'][k] for c in cs)/sum(c['error_energy_m2_s'] for c in cs) for k in ('before_pulse','during_pulse','after_pulse')},
                           reference_first_2s_mean_fraction=float(np.mean([c['reference_first_2s_fraction'] for c in cs])),
                           paired_mean_normalized_mse_effects={k:float(np.mean([c['normalized_mse_effects'][k] for c in cs])) for k in cs[0]['normalized_mse_effects']})
    buckets=[]
    for mass in (False,True):
        for delay in (False,True):
            rs=[r for r in original if (r['run_config']['plant']['mass_kg']>=1.475)==mass and (r['run_config']['conditions']['measurement_delay_s']>=.2)==delay]
            buckets.append(dict(large_mass=mass,long_delay=delay,**summarize(rs)))
    models=read(SOURCE/'linear-models.json');grid=[]
    for e in models['entries']:
        if e['role']!='frozen_candidate':continue
        values=np.linalg.eigvals(np.array(e['model']['closed']['A']));dt=e['model']['dt_s'];rho=float(max(abs(values)))
        osc=[v for v in values if v.imag>1e-8];dominant=max(osc,key=abs) if osc else None
        grid.append(dict(mass_kg=e['mass_kg'],delay_s=e['delay_s'],spectral_radius=rho,decay_rate_per_s=-math.log(rho)/dt,
                         oscillatory_decay_per_s=-math.log(abs(dominant))/dt if dominant is not None else None,
                         oscillatory_frequency_hz=float(np.angle(dominant)/(2*math.pi*dt)) if dominant is not None else None))
    transitions={t:dict(repaired=sum(r['case_id'] in failed and not lookup[(r['case_id'],t)]['issues'] for r in original),
                        regressed=sum(r['case_id'] not in failed and bool(lookup[(r['case_id'],t)]['issues']) for r in original)) for t in ('noise_off','pulse_off','both_off','delay_off','matched_nominal')}
    result=dict(scope='Observed-input diagnostic study, not validation of a new controller',new_runs=800,baseline_changed=False,
                cohorts=cohort,domain={t:summarize([lookup[(r['case_id'],t)] for r in original if r['family']=='fresh_domain']) for t in ('noise_off','pulse_off','both_off','delay_off','matched_nominal')},
                transitions=transitions,mass_delay_buckets=buckets,cases=cases,finite_internal_grid=grid,
                causality=dict(cases=160,verified_prefix_actions=prefix_actions,max_request_difference_before_information=maximum_prefix_error,
                               scope='Same-noise pulse/no-pulse pair before the first changed sample can arrive; not a universal performance lower bound'),
                static_feasibility=dict(all_within_limit=all(c['static_headroom_N']>=0 for c in cases),minimum_headroom_N=min(c['static_headroom_N'] for c in cases)))
    write(OUT/'analysis.json',result)
    with (OUT/'case-diagnosis.csv').open('w',encoding='utf-8-sig',newline='') as f:
        fields=['case_id','family','unmet','regressed','nrmse','action','saturation_fraction','static_headroom_N','prediction_rmse_m','available_sensor_rmse_m','before_pulse_fraction','during_pulse_fraction','after_pulse_fraction']
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader()
        for c in cases:writer.writerow({**{k:c[k] for k in fields if k in c},**{k+'_fraction':v for k,v in c['energy_fraction'].items()}})
    print(json.dumps(dict(cohorts=cohort,mass_delay_buckets=buckets,transitions=transitions,causality=result['causality'],static=result['static_feasibility'])))
if __name__=='__main__':main()
