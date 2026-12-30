"""Bounded filtered-residual predictor comparison against the latest preset."""
from copy import deepcopy
import itertools,math
from pathlib import Path
import refine_pulse_compensation as pulse
from controlstresslab.experiment import atomic_json,sha
from controlstresslab.refinement import default_config,validation_cases

def shortlist(accepted,screens,limit):
    keys=('ki','kd','smith_filter_s','smith_prediction_weight');allc=shortlist.all_candidates
    def value(c,k):return math.log(c['parameters'][k]) if k in keys[:2] else c['parameters'].get(k,0.)
    bounds=[(min(value(c,k) for c in allc),max(value(c,k) for c in allc)) for k in keys]
    vectors={c['candidate_id']:[(value(c,k)-lo)/(hi-lo) if hi>lo else 0. for k,(lo,hi) in zip(keys,bounds)] for c in accepted}
    chosen=[accepted[0]];remaining=accepted[1:]
    def pick(key):
        if remaining and len(chosen)<limit:
            c=min(remaining,key=key);chosen.append(c);remaining.remove(c)
    pick(lambda c:(-next(s['worst_decay_rate_per_s'] for s in screens if s['candidate_id']==c['candidate_id']),c['candidate_id']))
    pick(lambda c:(-c['parameters'].get('smith_prediction_weight',0.),c['candidate_id']))
    while remaining and len(chosen)<limit:pick(lambda c:(-min(sum((x-y)**2 for x,y in zip(vectors[c['candidate_id']],vectors[b['candidate_id']])) for b in chosen),c['candidate_id']))
    return chosen,dict(limit=limit,selected_ids=[c['candidate_id'] for c in chosen],stable_not_simulated_ids=[c['candidate_id'] for c in remaining],
                       parameter_keys=list(keys),normalization_bounds=bounds,rule='baseline; fastest decay; largest Smith weight; farthest parameters; lower id ties')

def prepare():
    if pulse.OUT.exists():raise FileExistsError(pulse.OUT)
    tests=pulse.ROOT/'outputs/filtered-predictor-full-tests-2026-11-02.log'
    assert 'Ran 272 tests' in tests.read_text(encoding='utf-8') and '\nOK\n' in tests.read_text(encoding='utf-8')
    previous=pulse.read(pulse.ROOT/'outputs/pid-observer-reference-2026-11-02/plan.json')
    active=pulse.read(pulse.ROOT/'configs/active-second-order-joint.json');p=active['base']['controllers'][1]['parameters']
    candidates=[dict(candidate_id=0,method='baseline',parameters=deepcopy(p),baseline=True)]
    for filtering,weight,ki,kd in itertools.product((0.,.05,.1,.2),(.5,1.),(.75,1.,1.25),(1.,1.25)):
        params=dict(p,smith_filter_s=filtering,smith_prediction_weight=weight,ki=p['ki']*ki,kd=p['kd']*kd,derivative_filter_s=p['derivative_filter_s']*math.sqrt(kd))
        candidates.append(dict(candidate_id=len(candidates),method=pulse.METHOD,parameters=params))
    assert len(candidates)==49
    training=deepcopy(previous['training']+previous['phases'][0]['validation']);assert len(training)==len({c['input_sha256'] for c in training})==400
    for c in training:
        c['source_role']='observed_development'
        c['case_id']+='_'+c['input_sha256'][:12]
    assert len({c['case_id'] for c in training})==len(training)
    observed=set(previous['observed_input_sha256']);observed.update(c['input_sha256'] for c in training)
    c=default_config();c.update(validation_seeds=[192101,192102,192103,192104],boundary_seed=193991)
    phase=dict(method=pulse.METHOD,candidates=candidates,validation=validation_cases(c,active,observed))
    plan=dict(schema='filtered-predictor-plan-1.0',active=active,training=training,phases=[phase],observed_input_sha256=sorted(observed),
              protocol_sha256=sha(pulse.PROTOCOL),baseline_preset_sha256=sha(pulse.ROOT/'configs/active-second-order-joint.json'),
              baseline_config_file='configs/active-second-order-joint.json',minimum_decay_rate_per_s=previous['minimum_decay_rate_per_s'],
              max_new_runs=5208,max_intervals=3600000,screen_shortlist_limit=12,full_tests_sha256=sha(tests),source_plan_sha256=sha(pulse.ROOT/'outputs/pid-observer-reference-2026-11-02/plan.json'))
    pulse.OUT.mkdir();atomic_json(pulse.OUT/'plan.json',plan);(pulse.OUT/'protocol.md').write_bytes(pulse.PROTOCOL.read_bytes());(pulse.OUT/'runner-source.py').write_bytes(Path(__file__).read_bytes())
    (pulse.OUT/'full-tests.log').write_bytes(tests.read_bytes())
    (pulse.OUT/'phase-runner-source.py').write_bytes((pulse.ROOT/'scripts/refine_pulse_compensation.py').read_bytes());return plan

if __name__=='__main__':
    pulse.OUT=pulse.ROOT/'outputs/filtered-predictor-2026-11-02';pulse.METHOD='filtered_smith_dob';pulse.PROTOCOL=pulse.ROOT/'docs/FILTERED_PREDICTOR_PROTOCOL.md'
    pulse.budget_shortlist=shortlist
    pulse.run(prepare())
