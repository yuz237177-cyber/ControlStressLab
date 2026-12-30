"""Independent stdlib check of diagnostic counts, time partitions and causality."""
import csv,hashlib,json,math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs/observer-residual-diagnosis-2026-11-02'
SOURCE=ROOT/'outputs/compensation-followup-2026-11-02/pid_dob_followup'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def rows(p):
    with p.open(encoding='utf-8') as f:return list(csv.DictReader(f))
def eq(a,b):assert math.isclose(a,b,rel_tol=1e-10,abs_tol=1e-12),(a,b)
def main():
    target=OUT/'analysis-audit.json'
    if target.exists():raise FileExistsError(target)
    a=read(OUT/'analysis.json');source=read(SOURCE/'validation/results.json');original={r['case_id']:r for r in source if r['candidate_id']==1}
    before={r['stimulus_sha256']:r for r in source if r['candidate_id']==0}
    diag={(r['original_case_id'],r['family']):r for r in read(OUT/'counterfactuals/results.json')};byid={c['case_id']:c for c in a['cases']}
    assert original.keys()==byid.keys() and len(original)==160
    actions=0;prefix_error=0.
    for cid,r in original.items():
        c=byid[cid];assert c['unmet']==bool(r['issues']) and c['regressed']==(bool(r['issues']) and not before[r['stimulus_sha256']]['issues'])
        eq(c['nrmse'],r['metrics']['normalized_rmse']);config=r['run_config'];start=config['disturbance']['start_s'];stop=start+config['disturbance']['pulse_width_s']
        raw=rows(SOURCE/'validation'/r['trace_file']);window=[x for x in raw if float(x['time_s'])>=r['scenario']['evaluation_start_s']-1e-12 and float(x['interval_s'])>0]
        energy=lambda rs:math.fsum((float(x['reference'])-float(x['output']))**2*float(x['interval_s']) for x in rs)
        total=energy(window);eq(total,c['error_energy_m2_s'])
        eq(energy([x for x in window if float(x['time_s'])<start-1e-12]),c['energy']['before_pulse'])
        eq(energy([x for x in window if start-1e-12<=float(x['time_s'])<stop-1e-12]),c['energy']['during_pulse'])
        eq(energy([x for x in window if float(x['time_s'])>=stop-1e-12]),c['energy']['after_pulse'])
        for key,v in c['energy'].items():eq(v/total,c['energy_fraction'][key])
        dt=config['conditions']['dt_s'];arrival=start+config['conditions']['measurement_delay_s']+dt
        nopulse=rows(OUT/'counterfactuals'/diag[cid,'pulse_off']['trace_file'])
        changes=[]
        for x,y in zip(raw[:-1],nopulse[:-1]):
            difference=abs(float(x['requested_input'])-float(y['requested_input']));t=float(x['time_s'])
            if t<arrival-1e-12:assert difference<1e-11;prefix_error=max(prefix_error,difference);actions+=1
            if difference>1e-10:changes.append(t)
        assert not changes or min(changes)>=arrival-1e-12
        eq(config['conditions']['input_limit']-max(abs(config['plant']['stiffness_N_m']*float(x['reference'])-float(x['disturbance'])) for x in raw),c['static_headroom_N'])
        q=r['metrics']['normalized_rmse']**2;v={t:diag[cid,t]['metrics']['normalized_rmse']**2 for t in ('noise_off','pulse_off','both_off')}
        eq(q-v['noise_off'],c['normalized_mse_effects']['noise_at_pulse_on']);eq(q-v['pulse_off'],c['normalized_mse_effects']['pulse_at_noise_on'])
        eq(q-v['noise_off']-v['pulse_off']+v['both_off'],c['normalized_mse_effects']['noise_pulse_interaction'])
    for label,pred in (('all_160',lambda r:True),('remaining_53',lambda r:bool(r['issues'])),('regressed_2',lambda r:bool(r['issues']) and not before[r['stimulus_sha256']]['issues'])):
        ids=[cid for cid,r in original.items() if pred(r)];cohort=a['cohorts'][label]
        for t in ('original','noise_off','pulse_off','both_off','delay_off','matched_nominal'):
            rs=[original[cid] if t=='original' else diag[cid,t] for cid in ids];summary=cohort['original'] if t=='original' else cohort['treatments'][t]
            assert summary['n']==len(rs) and summary['unmet']==sum(bool(r['issues']) for r in rs)
            eq(summary['mean_nrmse'],math.fsum(r['metrics']['normalized_rmse'] for r in rs)/len(rs))
        for key in ('before_pulse','during_pulse','after_pulse'):eq(cohort['pooled_energy_fraction'][key],math.fsum(byid[cid]['energy'][key] for cid in ids)/math.fsum(byid[cid]['error_energy_m2_s'] for cid in ids))
    assert actions==a['causality']['verified_prefix_actions'];eq(prefix_error,a['causality']['max_request_difference_before_information'])
    assert read(OUT/'design-audit.json')['passed'] and read(OUT/'independent-audit.json')['passed']
    plan=read(OUT/'plan.json');assert hashlib.sha256((ROOT/'configs/active-second-order-observer.json').read_bytes()).hexdigest()==plan['baseline_preset_sha256']
    result=dict(passed=True,cases=160,prefix_actions=actions,baseline_unchanged=True,
                checked=['cohort counts and mean NRMSE','non-overlapping raw squared-error windows','factorial normalized-MSE differences',
                         'same-input controls before first changed measurement arrival','static input headroom'],
                scope='Observed simulation diagnostics; no new controller validation or overall failure-probability claim')
    target.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))
if __name__=='__main__':main()
