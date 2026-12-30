"""Bounded observer-only refinement with current accuracy and decay gates."""
from copy import deepcopy
import itertools,json
from pathlib import Path
import run_compensation_study as study
from controlstresslab.experiment import atomic_json,sha
from controlstresslab.refinement import default_config,validation_cases,select,comparison
from controlstresslab.tuning_validation import reserve_observations

ROOT=study.ROOT
OUT=ROOT/'outputs/pulse-compensation-2026-11-02'
METHOD='observer_fixed_pid'
PROTOCOL=ROOT/'docs/PULSE_COMPENSATION_PROTOCOL.md'

def read(p):return json.loads(p.read_text(encoding='utf-8'))

def prepare():
    if OUT.exists():raise FileExistsError(OUT)
    old=read(ROOT/'outputs/compensation-followup-2026-11-02/plan.json')
    active=read(ROOT/'configs/active-second-order-observer.json');p=active['base']['controllers'][1]['parameters']
    candidates=[dict(candidate_id=0,method='baseline',parameters=deepcopy(p),baseline=True)]
    for wo,gain,mass in itertools.product((4.,6.,8.,10.),(.1,.25,.5,.75),(.5,.75)):
        params=dict(p,dob_bandwidth=wo,dob_gain=gain,nominal_mass=mass)
        if params==p:continue
        candidates.append(dict(candidate_id=len(candidates),method=METHOD,parameters=params))
    assert len(candidates)==32
    training=deepcopy(old['training']+old['phases'][0]['validation'])
    assert len(training)==len({c['input_sha256'] for c in training})==240
    for c in training:c['source_role']='observed_development'
    observed=set(old['observed_input_sha256']);observed.update(c['input_sha256'] for c in training)
    observed.update(r['stimulus_sha256'] for r in read(ROOT/'outputs/observer-residual-diagnosis-2026-11-02/counterfactuals/results.json'))
    config=default_config();config.update(validation_seeds=[162101,162102,162103,162104],boundary_seed=163991)
    phase=dict(method=METHOD,candidates=candidates,validation=validation_cases(config,active,observed))
    base_screen=study.screen(active['base'],candidates[0]);assert base_screen['passed']
    plan=dict(schema='pulse-compensation-plan-1.0',active=active,training=training,phases=[phase],observed_input_sha256=sorted(observed),
              protocol_sha256=sha(PROTOCOL),baseline_preset_sha256=sha(ROOT/'configs/active-second-order-observer.json'),
              minimum_decay_rate_per_s=base_screen['worst_decay_rate_per_s'],max_new_runs=8088,max_intervals=5328000,
              source_plan_sha256=sha(ROOT/'outputs/compensation-followup-2026-11-02/plan.json'))
    OUT.mkdir();atomic_json(OUT/'plan.json',plan);(OUT/'protocol.md').write_bytes(PROTOCOL.read_bytes());(OUT/'runner-source.py').write_bytes(Path(__file__).read_bytes())
    return plan

def performance(records,cid,thresholds):
    groups=comparison([r for r in records if r['candidate_id'] in (0,cid)],0,cid,thresholds)
    checks={}
    for family,g in groups.items():
        checks[family+'_unmet']=g['improved']['unsuccessful']<=g['baseline']['unsuccessful']
        for key in ('error_max','saturation_max','variation_max'):checks[family+'_'+key]=g['improved']['violations'][key]<=g['baseline']['violations'][key]
        checks[family+'_mean_error']=g['improved']['mean']['normalized_rmse']<=g['baseline']['mean']['normalized_rmse']
    checks['worst_error']=max(r['metrics']['normalized_rmse'] for r in records if r['candidate_id']==cid)<=max(r['metrics']['normalized_rmse'] for r in records if r['candidate_id']==0)
    checks['strict_improvement']=sum(g['improved']['unsuccessful'] for g in groups.values())<sum(g['baseline']['unsuccessful'] for g in groups.values()) or all(g['improved']['mean']['normalized_rmse']<=g['baseline']['mean']['normalized_rmse'] for g in groups.values()) and any(g['improved']['mean']['normalized_rmse']<g['baseline']['mean']['normalized_rmse'] for g in groups.values())
    return checks,groups

def recovery_checks(values,cid):
    rows=[r for r in values if r['candidate_id']==cid];base=[r for r in values if r['candidate_id']==0]
    result=dict(completed_and_tail=all(r['completed'] and r['recovery_after_release_s'] is not None and r['final_10s_max_abs_error']<=.01 for r in rows))
    for initial in (True,False):
        result['initial_worst' if initial else 'pulse_worst']=all(r['recovery_after_release_s'] is not None for r in rows) and max(r['recovery_after_release_s'] for r in rows if (r['family']=='initial_offset')==initial)<=max(r['recovery_after_release_s'] for r in base if (r['family']=='initial_offset')==initial)+1e-9
    return result

def budget_shortlist(accepted,screens,limit):
    """Choose diverse stable parameters before any nonlinear candidate outcomes."""
    import math
    keys=('kp','ki','kd','derivative_filter_s','dob_bandwidth','dob_gain','nominal_mass','derivative_reference_weight')
    def transform(p,key):return math.log(p[key]) if key in keys[:4] else p[key]
    vectors={c['candidate_id']:[transform(c['parameters'],key) for key in keys] for c in accepted}
    # Bounds come from the complete frozen set, passed separately by the plan.
    all_candidates=budget_shortlist.all_candidates
    bounds=[(min(transform(c['parameters'],key) for c in all_candidates),max(transform(c['parameters'],key) for c in all_candidates)) for key in keys]
    vectors={cid:[(v-lo)/(hi-lo) if hi>lo else 0. for v,(lo,hi) in zip(values,bounds)] for cid,values in vectors.items()}
    selected=[accepted[0]]
    remaining=accepted[1:]
    def pick(key):
        if remaining and len(selected)<limit:
            c=min(remaining,key=key);selected.append(c);remaining.remove(c)
    pick(lambda c:(-next(s['worst_decay_rate_per_s'] for s in screens if s['candidate_id']==c['candidate_id']),c['candidate_id']))
    pick(lambda c:(-c['parameters']['dob_gain'],c['candidate_id']))
    while remaining and len(selected)<limit:
        pick(lambda c:(-min(sum((x-y)**2 for x,y in zip(vectors[c['candidate_id']],vectors[a['candidate_id']])) for a in selected),c['candidate_id']))
    return selected,dict(limit=limit,selected_ids=[c['candidate_id'] for c in selected],stable_not_simulated_ids=[c['candidate_id'] for c in remaining],
                         parameter_keys=list(keys),normalization_bounds=bounds,rule='baseline; fastest decay; largest compensation; farthest parameter distance; lower id ties')

def run(plan):
    study.PROTOCOL=PROTOCOL;study.OUT=OUT
    phase=plan['phases'][0];root=OUT/METHOD;root.mkdir();active=plan['active'];accepted=[];screens=[]
    for c in phase['candidates']:
        result=study.screen(active['base'],c);result['schur_passed']=result['passed']
        result['passed']=result['passed'] and result['worst_decay_rate_per_s']>=plan['minimum_decay_rate_per_s']-1e-9
        screens.append(dict(candidate_id=c['candidate_id'],**result))
        if result['passed']:accepted.append(c)
    atomic_json(root/'linear-screen.json',dict(candidates=screens));assert accepted[0]['candidate_id']==0
    if 'screen_shortlist_limit' in plan:
        budget_shortlist.all_candidates=phase['candidates']
        accepted,budget=budget_shortlist(accepted,screens,plan['screen_shortlist_limit'])
        atomic_json(root/'linear-budget-selection.json',budget)
    print('STABILITY_ACCEPTED',len(accepted),'of',len(phase['candidates']),flush=True)
    records=study.stage(root/'development',active,plan['training'],accepted,'development')
    _,assessed=select(accepted,records,active['thresholds'],len(plan['training']));short=[];decisions=[]
    for c in assessed[1:]:
        gates,groups=performance(records,c['candidate_id'],active['thresholds']);decisions.append(dict(candidate_id=c['candidate_id'],checks=gates,groups=groups))
        if not c['score'][0] and all(gates.values()):short.append(c)
    finalists=sorted(short,key=lambda c:(*c['score'],c['candidate_id']))[:3]
    atomic_json(root/'development-decision.json',dict(candidates=assessed,checks=decisions,short_eligible_ids=[c['candidate_id'] for c in short],finalist_ids=[c['candidate_id'] for c in finalists]))
    if not finalists:
        atomic_json(root/'decision.json',dict(approved=False,outcome='no_development_candidate',validation_started=False));print('NO_SHORT_CANDIDATE',flush=True);return
    rec_cases=study.recovery_cases(active)
    records=study.stage(root/'recovery-development',active,rec_cases,[accepted[0]]+finalists,'recovery-development')
    values=study.recovery_summary(root/'recovery-development',rec_cases,records);atomic_json(root/'recovery-development-summary.json',dict(cases=values))
    long_checks=[dict(candidate_id=c['candidate_id'],checks=recovery_checks(values,c['candidate_id'])) for c in finalists]
    eligible=[c for c in finalists if all(next(x['checks'] for x in long_checks if x['candidate_id']==c['candidate_id']).values())]
    atomic_json(root/'recovery-development-decision.json',dict(candidates=long_checks,eligible_ids=[c['candidate_id'] for c in eligible]))
    if not eligible:
        atomic_json(root/'decision.json',dict(approved=False,outcome='no_recovery_candidate',validation_started=False));print('NO_LONG_CANDIDATE',flush=True);return
    best=min(eligible,key=lambda c:(*c['score'],c['candidate_id']))
    selection=dict(candidate=best,baseline=accepted[0],eligible_ids=[c['candidate_id'] for c in eligible],master_plan_sha256=sha(OUT/'plan.json'),
                   development_checksums_sha256=sha(root/'development/checksums.json'),recovery_checksums_sha256=sha(root/'recovery-development/checksums.json'),selected_before_validation=True)
    atomic_json(root/'selection.json',selection);h=sha(root/'selection.json');print('FROZEN',best['candidate_id'],best['score'],flush=True)
    roles=[dict(accepted[0],candidate_id=0),dict(best,candidate_id=1)]
    reserve_observations(root,[c['input_sha256'] for c in phase['validation']],h)
    fresh=study.stage(root/'validation',active,phase['validation'],roles,'validation',h)
    checks,groups=performance(fresh,1,active['thresholds']);atomic_json(root/'validation-summary.json',dict(groups=groups,selection_sha256=h))
    recs=study.stage(root/'recovery-final',active,rec_cases,roles,'recovery-final',h)
    values=study.recovery_summary(root/'recovery-final',rec_cases,recs);atomic_json(root/'recovery-final-summary.json',dict(cases=values));checks.update({'recovery_'+k:v for k,v in recovery_checks(values,1).items()})
    scopes=study.scope_cases(active);recs=study.stage(root/'scope-final',active,scopes,roles,'scope-final',h)
    tails=study.recovery_summary(root/'scope-final',scopes,recs);atomic_json(root/'scope-final-summary.json',dict(cases=tails))
    checks['scope_tail']=all(r['completed'] and r['final_10s_max_abs_error']<=.01 for r in tails)
    atomic_json(root/'decision.json',dict(approved=False,performance_gates_passed=all(checks.values()),checks=checks,
                                        independent_audit_pending=True,selection_sha256=h,validation_started=True))
    print('FRESH_GATES',json.dumps(checks),flush=True)

if __name__=='__main__':run(prepare())
