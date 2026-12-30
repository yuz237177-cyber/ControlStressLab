"""Independent bounded selection/freeze audit; no imports from product modules."""
import hashlib,itertools,json,math,random,sys
from pathlib import Path
import numpy as np
from check_compensation_evidence import independent_matrix
from audit_pulse_compensation import score,close
from audit_compensation_selection import recovery
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs/pid-observer-joint-2026-11-02';PHASE=OUT/'joint_observer_pid'
DEVELOPMENT_FOLDER='development'
TARGET_NAME='selection-audit.json'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def groups(records,cid):
    result={}
    for family in ('boundary','fresh_domain'):
        result[family]={}
        for i,role in ((0,'baseline'),(cid,'improved')):
            rs=[r for r in records if r['candidate_id']==i and r['family']==family]
            result[family][role]=dict(n=len(rs),unmet=sum(bool(r['issues']) for r in rs),mean=sum(r['metrics']['normalized_rmse'] for r in rs)/len(rs),
                counts={k:sum(r['metrics'][m]>v for r in rs) for k,m,v in (('error_max','normalized_rmse',.25),('saturation_max','saturation_fraction',.1),('variation_max','input_variation_rate',2.))})
    return result
def gates(records,cid):
    g=groups(records,cid);result={}
    for f,roles in g.items():
        b=roles['baseline'];c=roles['improved'];result[f+'_unmet']=c['unmet']<=b['unmet']
        for k in c['counts']:result[f+'_'+k]=c['counts'][k]<=b['counts'][k]
        result[f+'_mean_error']=c['mean']<=b['mean']
    result['worst_error']=max(r['metrics']['normalized_rmse'] for r in records if r['candidate_id']==cid)<=max(r['metrics']['normalized_rmse'] for r in records if r['candidate_id']==0)
    result['strict_improvement']=sum(v['improved']['unmet'] for v in g.values())<sum(v['baseline']['unmet'] for v in g.values()) or all(v['improved']['mean']<=v['baseline']['mean'] for v in g.values()) and any(v['improved']['mean']<v['baseline']['mean'] for v in g.values())
    return result
def long_gates(rows,cid):
    candidate=[r for r in rows if r['candidate_id']==cid];base=[r for r in rows if r['candidate_id']==0]
    ok=all(r['completed'] and r['recovery_after_release_s'] is not None and r['final_10s_max_abs_error']<=.01 for r in candidate)
    result=dict(completed_and_tail=ok)
    for initial,key in ((True,'initial_worst'),(False,'pulse_worst')):
        result[key]=all(r['recovery_after_release_s'] is not None for r in candidate) and max(r['recovery_after_release_s'] for r in candidate if (r['family']=='initial_offset')==initial)<=max(r['recovery_after_release_s'] for r in base if (r['family']=='initial_offset')==initial)+1e-9
    return result
def main():
    target=OUT/TARGET_NAME
    if target.exists():raise FileExistsError(target)
    plan=read(OUT/'plan.json');phase=plan['phases'][0];candidates=phase['candidates'];p=candidates[0]['parameters']
    baseline_path=ROOT/plan.get('baseline_config_file','configs/active-second-order-observer.json')
    assert sha(OUT/'protocol.md')==plan['protocol_sha256'] and sha(baseline_path)==plan['baseline_preset_sha256']
    assert read(baseline_path)['base']['controllers'][1]['parameters']==p
    expected=[p]
    for kd,ki,gain in itertools.product((1.,1.3,1.6,2.),(1.,1.25,1.6,2.),(.25,.5,.75,1.)):
        v=dict(p,kd=p['kd']*kd,ki=p['ki']*ki,dob_gain=gain,derivative_filter_s=p['derivative_filter_s']*math.sqrt(kd))
        if v!=p:expected.append(v)
    rng=random.Random(171041)
    for _ in range(32):
        v=dict(p)
        for k,lo,hi in (('kp',.8,2.4),('ki',.6,1.8),('kd',3.,7.),('derivative_filter_s',.08,.18)):v[k]=math.exp(rng.uniform(math.log(lo),math.log(hi)))
        v.update(dob_bandwidth=rng.choice((4.,6.,8.)),dob_gain=rng.choice((.25,.5,.75)),nominal_mass=rng.choice((.5,.65,.75)),derivative_reference_weight=rng.choice((.25,.5,.75)));expected.append(v)
    if plan['schema']=='nominal-feedback-plan-1.0':
        expected=[p]
        for mass,ki,kd,gain in itertools.product((.5,.55,.6,.65,.7),(.8,1.,1.2),(.9,1.,1.1),(.15,.25)):
            v=dict(p,nominal_mass=mass,ki=p['ki']*ki,kd=p['kd']*kd,dob_gain=gain,derivative_filter_s=p['derivative_filter_s']*math.sqrt(kd))
            if v!=p:expected.append(v)
        assert len(expected)==90
    elif plan['schema']=='filtered-predictor-plan-1.0':
        expected=[p]
        for filtering,weight,ki,kd in itertools.product((0.,.05,.1,.2),(.5,1.),(.75,1.,1.25),(1.,1.25)):
            expected.append(dict(p,smith_filter_s=filtering,smith_prediction_weight=weight,ki=p['ki']*ki,kd=p['kd']*kd,derivative_filter_s=p['derivative_filter_s']*math.sqrt(kd)))
        assert len(expected)==49
    elif plan['schema']=='pid-observer-reference-followup-1.0':
        previous_path=ROOT/'outputs/pid-observer-joint-2026-11-02/plan.json'
        assert sha(previous_path)==plan['source_plan_sha256']
        previous=read(previous_path);expected=[p]
        for anchor in (0,4,8,12,70):
            for weight in (.25,.5,.75,1.):
                v=dict(previous['phases'][0]['candidates'][anchor]['parameters'],derivative_reference_weight=weight)
                if v!=p:expected.append(v)
        assert len(expected)==20
    else:assert len(expected)==96
    assert len(candidates)==len(expected)
    assert all(c['candidate_id']==i and c['parameters']==expected[i] for i,c in enumerate(candidates))
    screens=read(PHASE/'linear-screen.json')['candidates'];independent=[];points=0;maximum=0.
    for s in screens:
        radii=[]
        for point in s['points']:
            d=round(point['delay_s']/.02);n=(13+3*d) if 'smith_filter_s' in expected[s['candidate_id']] else (10+2*d)
            model=dict(controller='PID_aw',parameters=expected[s['candidate_id']],dt_s=.02,delay_samples=d,closed=dict(A=np.zeros((n,n)).tolist()))
            physical=dict(mass_kg=point['mass_kg'],damping_N_s_m=.6,stiffness_N_m=4.)
            rho=float(max(abs(np.linalg.eigvals(independent_matrix(model,physical)))));difference=abs(rho-point['spectral_radius']);maximum=max(maximum,difference)
            assert difference<1e-8;radii.append(rho);points+=1
        schur=all(rho<1-1e-8 for rho in radii);assert schur==s['schur_passed']
        if schur:assert len(radii)==80
        independent.append(dict(cid=s['candidate_id'],schur=schur,alpha=min(-math.log(rho)/.02 for rho in radii)))
    minimum=independent[0]['alpha'];stable=[]
    for row,s in zip(independent,screens):
        passed=row['schur'] and row['alpha']>=minimum-1e-8;assert passed==s['passed']
        if passed:stable.append(row['cid'])
    if plan['schema']=='nominal-feedback-plan-1.0':keys=('ki','kd','nominal_mass','dob_gain');logkeys=keys[:2]
    else:
        keys=('ki','kd','smith_filter_s','smith_prediction_weight') if plan['schema']=='filtered-predictor-plan-1.0' else ('kp','ki','kd','derivative_filter_s','dob_bandwidth','dob_gain','nominal_mass','derivative_reference_weight')
        logkeys=keys[:2] if plan['schema']=='filtered-predictor-plan-1.0' else keys[:4]
    transform=lambda c,k:math.log(expected[c][k]) if k in logkeys else expected[c].get(k,0.)
    bounds=[(min(transform(c,k) for c in range(len(expected))),max(transform(c,k) for c in range(len(expected)))) for k in keys]
    vectors={c:[(transform(c,k)-lo)/(hi-lo) if hi>lo else 0. for k,(lo,hi) in zip(keys,bounds)] for c in stable}
    chosen=[0];remaining=[c for c in stable if c!=0]
    if plan['schema']=='nominal-feedback-plan-1.0':
        for mass in (.55,.6,.65,.7):
            anchor=next((c for c in remaining if expected[c]==dict(p,nominal_mass=mass)),None)
            if anchor is not None and len(chosen)<plan['screen_shortlist_limit']:chosen.append(anchor);remaining.remove(anchor)
    if remaining:best=min(remaining,key=lambda c:(-screens[c]['worst_decay_rate_per_s'],c));chosen.append(best);remaining.remove(best)
    gainkey='smith_prediction_weight' if plan['schema']=='filtered-predictor-plan-1.0' else 'dob_gain'
    if remaining and plan['schema']!='nominal-feedback-plan-1.0':best=min(remaining,key=lambda c:(-expected[c].get(gainkey,0.),c));chosen.append(best);remaining.remove(best)
    while remaining and len(chosen)<plan['screen_shortlist_limit']:
        best=min(remaining,key=lambda c:(-min(sum((x-y)**2 for x,y in zip(vectors[c],vectors[b])) for b in chosen),c));chosen.append(best);remaining.remove(best)
    budget=read(PHASE/'linear-budget-selection.json');assert chosen==budget['selected_ids'] and remaining==budget['stable_not_simulated_ids']
    close([list(v) for v in bounds],budget['normalization_bounds'])
    records=read(PHASE/DEVELOPMENT_FOLDER/'results.json');assert len(records)==len(plan['training'])*len(chosen) and {r['candidate_id'] for r in records}==set(chosen)
    for key in ('case_id','trace_file'):
        assert len({r[key] for r in records})==len(records),('duplicate evidence identity',key)
    saved=read(PHASE/'development-decision.json');scores={};eligible=[]
    for cid in chosen:
        rs=[r for r in records if r['candidate_id']==cid];assert {r['stimulus_sha256'] for r in rs}=={c['input_sha256'] for c in plan['training']}
        assert all(next(c['parameters'] for c in r['run_config']['controllers'] if c['name']=='PID_aw')==expected[cid] for r in rs)
        scores[cid]=score(rs,plan['active']['thresholds']);close(scores[cid],next(c['score'] for c in saved['candidates'] if c['candidate_id']==cid))
        if cid:
            checks=gates(records,cid);assert checks==next(r['checks'] for r in saved['checks'] if r['candidate_id']==cid)
            if all(checks.values()):eligible.append(cid)
    # Saved eligibility follows accepted (budget) order; ranking is lexicographic.
    assert saved['short_eligible_ids']==eligible
    finalists=sorted(eligible,key=lambda c:(*scores[c],c))[:3];assert finalists==saved['finalist_ids']
    decision=read(PHASE/'decision.json');fresh={c['input_sha256'] for c in phase['validation']}
    assert len(fresh)==160 and not fresh.intersection(plan['observed_input_sha256'])
    result=dict(passed=True,screen_points=points,max_spectral_radius_difference=maximum,schur_candidates=sum(r['schur'] for r in independent),
                decay_accepted=len(stable),budget_selected_ids=chosen,development_runs=len(records),short_eligible_ids=eligible,finalist_ids=finalists,
                baseline_unchanged=True)
    if not finalists:
        assert decision['outcome']=='no_development_candidate' and not decision['validation_started'] and not (PHASE/'selection.json').exists()
    else:
        recover=recovery(PHASE,'recovery-development');longeligible=[];longsaved=read(PHASE/'recovery-development-decision.json')
        for cid in finalists:
            check=long_gates(recover,cid);assert check==next(r['checks'] for r in longsaved['candidates'] if r['candidate_id']==cid)
            if all(check.values()):longeligible.append(cid)
        assert longeligible==longsaved['eligible_ids'];result['long_eligible_ids']=longeligible
        if not longeligible:
            assert decision['outcome']=='no_recovery_candidate' and not decision['validation_started']
        else:
            selection=read(PHASE/'selection.json');cid=min(longeligible,key=lambda c:(*scores[c],c));h=sha(PHASE/'selection.json')
            assert selection['candidate']['candidate_id']==cid and selection['candidate']['parameters']==expected[cid]
            for key,path in (('master_plan_sha256',OUT/'plan.json'),('development_checksums_sha256',PHASE/'development/checksums.json'),('recovery_checksums_sha256',PHASE/'recovery-development/checksums.json')):assert selection[key]==sha(path)
            for stage in ('validation','recovery-final','scope-final'):
                assert read(PHASE/stage/'config.json')['selection_sha256']==h
                for r in read(PHASE/stage/'results.json'):
                    assert next(c['parameters'] for c in r['run_config']['controllers'] if c['name']=='PID_aw')==expected[cid if r['candidate_id']==1 else 0]
            fresh_records=read(PHASE/'validation/results.json');assert len(fresh_records)==320 and {r['stimulus_sha256'] for r in fresh_records}==fresh
            for stagecid in (0,1):assert len({r['stimulus_sha256'] for r in fresh_records if r['candidate_id']==stagecid})==160
            assert all(v['selection_sha256']==h for v in read(PHASE/'tuning-observations.json')['inputs'].values())
            check=gates(fresh_records,1);final=recovery(PHASE,'recovery-final');scope=recovery(PHASE,'scope-final')
            check.update({'recovery_'+k:v for k,v in long_gates(final,1).items()});check['scope_tail']=all(r['completed'] and r['final_10s_max_abs_error']<=.01 for r in scope)
            assert check==decision['checks'] and all(check.values())==decision['performance_gates_passed']
            result.update(selected_id=cid,selection_sha256=h,new_validation_runs=320,performance_gates_passed=all(check.values()))
    result['outcome']=decision.get('outcome','performance_checked_independent_promotion_pending')
    target.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))
if __name__=='__main__':
    if sys.argv[1:]:
        OUT=Path(sys.argv[1]).resolve();PHASE=OUT/read(OUT/'plan.json')['phases'][0]['method']
    main()
