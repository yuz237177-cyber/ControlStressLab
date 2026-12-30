"""Independent screen, selection and no-promotion audit for fixed-PID study."""
from copy import deepcopy
import hashlib,json,math
from pathlib import Path
import numpy as np
from check_compensation_evidence import independent_matrix
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs/pulse-compensation-2026-11-02'
PHASE=OUT/'observer_fixed_pid'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def close(a,b):
    if isinstance(a,list):
        assert len(a)==len(b)
        for x,y in zip(a,b):close(x,y)
    elif type(a) in (int,float):assert math.isclose(a,b,abs_tol=1e-10,rel_tol=1e-10),(a,b)
    else:assert a==b,(a,b)
def score(rs,t):
    assert all(r['metrics']['status']=='completed' for r in rs)
    excess=[max(0.,r['metrics'][m]/t[k]-1) for r in rs for k,m in (('error_max','normalized_rmse'),('saturation_max','saturation_fraction'),('variation_max','input_variation_rate'))]
    return [0,sum(bool(r['issues']) for r in rs),max(excess),sum(excess)/len(excess),sum(r['metrics']['normalized_rmse'] for r in rs)/len(rs),sum(r['metrics']['input_variation_rate'] for r in rs)/len(rs)]
def main():
    target=OUT/'selection-audit.json'
    if target.exists():raise FileExistsError(target)
    plan=read(OUT/'plan.json');assert sha(OUT/'protocol.md')==plan['protocol_sha256']
    assert sha(ROOT/'configs/active-second-order-observer.json')==plan['baseline_preset_sha256']
    candidates=plan['phases'][0]['candidates'];assert len(candidates)==32
    baseline=candidates[0]['parameters'];allowed={'dob_bandwidth','dob_gain','nominal_mass'}
    assert len({tuple(c['parameters'][k] for k in sorted(allowed)) for c in candidates})==32
    for c in candidates:
        assert {k:v for k,v in c['parameters'].items() if k not in allowed}=={k:v for k,v in baseline.items() if k not in allowed}
    screens=read(PHASE/'linear-screen.json')['candidates'];checked=0;max_rho_error=0.;independent=[]
    for screen in screens:
        params=candidates[screen['candidate_id']]['parameters'];rhos=[]
        for point in screen['points']:
            delay=round(point['delay_s']/.02);n=10+2*delay
            model=dict(controller='PID_aw',parameters=params,dt_s=.02,delay_samples=delay,closed=dict(A=np.zeros((n,n)).tolist()))
            plant=dict(mass_kg=point['mass_kg'],damping_N_s_m=.6,stiffness_N_m=4.)
            matrix=independent_matrix(model,plant);rho=float(max(abs(np.linalg.eigvals(matrix))));delta=abs(rho-point['spectral_radius']);max_rho_error=max(max_rho_error,delta)
            assert delta<1e-8,(screen['candidate_id'],point,delta)
            rhos.append(rho);checked+=1
        schur=all(rho<1-1e-8 for rho in rhos);assert schur==screen['schur_passed']
        if schur:assert len(rhos)==80
        alpha=min(-math.log(rho)/.02 for rho in rhos)
        independent.append(dict(candidate_id=screen['candidate_id'],schur=schur,worst_decay_per_s=alpha))
    required=independent[0]['worst_decay_per_s'];accepted=set()
    for row,screen in zip(independent,screens):
        passed=row['schur'] and row['worst_decay_per_s']>=required-1e-8
        assert passed==screen['passed'];
        if passed:accepted.add(row['candidate_id'])
    records=read(PHASE/'development/results.json');assert len(records)==240*len(accepted)==720
    assert {r['candidate_id'] for r in records}==accepted
    saved=read(PHASE/'development-decision.json');t=plan['active']['thresholds'];eligible=[]
    original=[r for r in records if r['candidate_id']==0]
    for cid in sorted(accepted):
        rs=[r for r in records if r['candidate_id']==cid];assert {r['stimulus_sha256'] for r in rs}=={c['input_sha256'] for c in plan['training']}
        assert all(next(c['parameters'] for c in r['run_config']['controllers'] if c['name']=='PID_aw')==candidates[cid]['parameters'] for r in rs)
        close(score(rs,t),next(c['score'] for c in saved['candidates'] if c['candidate_id']==cid))
        if cid==0:continue
        gates={}
        means=[]
        for family in ('boundary','fresh_domain'):
            before=[r for r in original if r['family']==family];after=[r for r in rs if r['family']==family]
            gates[family+'_unmet']=sum(bool(r['issues']) for r in after)<=sum(bool(r['issues']) for r in before)
            for key,metric in (('error_max','normalized_rmse'),('saturation_max','saturation_fraction'),('variation_max','input_variation_rate')):
                gates[family+'_'+key]=sum(r['metrics'][metric]>t[key] for r in after)<=sum(r['metrics'][metric]>t[key] for r in before)
            mean_before=sum(r['metrics']['normalized_rmse'] for r in before)/len(before);mean_after=sum(r['metrics']['normalized_rmse'] for r in after)/len(after)
            gates[family+'_mean_error']=mean_after<=mean_before;means.append((mean_before,mean_after))
        gates['worst_error']=max(r['metrics']['normalized_rmse'] for r in rs)<=max(r['metrics']['normalized_rmse'] for r in original)
        gates['strict_improvement']=sum(bool(r['issues']) for r in rs)<sum(bool(r['issues']) for r in original) or all(after<=before for before,after in means) and any(after<before for before,after in means)
        assert gates==next(x['checks'] for x in saved['checks'] if x['candidate_id']==cid)
        if all(gates.values()):eligible.append(cid)
    assert not eligible and saved['short_eligible_ids']==saved['finalist_ids']==[]
    decision=read(PHASE/'decision.json');assert decision['outcome']=='no_development_candidate' and not decision['approved'] and not decision['validation_started']
    assert not (PHASE/'selection.json').exists() and not (PHASE/'validation').exists()
    fresh={c['input_sha256'] for c in plan['phases'][0]['validation']};assert len(fresh)==160 and not fresh.intersection(plan['observed_input_sha256'])
    result=dict(passed=True,independent_screen_points=checked,max_spectral_radius_difference=max_rho_error,
                schur_candidates=sum(x['schur'] for x in independent),decay_accepted=len(accepted),development_runs=720,
                baseline_unchanged=True,fresh_validation_started=False,outcome='no_development_candidate',
                screen_evidence=independent,scope='Full independent internal matrices at all checked finite points, score/gate audit; not continuous-domain proof')
    target.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps({k:v for k,v in result.items() if k!='screen_evidence'}))
if __name__=='__main__':main()
