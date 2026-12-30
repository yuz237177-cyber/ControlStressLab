"""Predeclared fixed nominal-model and existing feedback co-design."""
from copy import deepcopy
import itertools,math
from pathlib import Path
import refine_pulse_compensation as pulse
from controlstresslab.experiment import atomic_json,sha
from controlstresslab.refinement import default_config,validation_cases

def candidates_for(p):
    candidates=[dict(candidate_id=0,method='baseline',parameters=deepcopy(p),baseline=True)]
    for mass,ki,kd,gain in itertools.product((.5,.55,.6,.65,.7),(.8,1.,1.2),(.9,1.,1.1),(.15,.25)):
        v=dict(p,nominal_mass=mass,ki=p['ki']*ki,kd=p['kd']*kd,dob_gain=gain,derivative_filter_s=p['derivative_filter_s']*math.sqrt(kd))
        if v==p:continue
        candidates.append(dict(candidate_id=len(candidates),method='nominal_feedback',parameters=v))
    assert len(candidates)==90
    return candidates

def shortlist(accepted,screens,limit):
    keys=('ki','kd','nominal_mass','dob_gain');allc=shortlist.all_candidates;base=allc[0]['parameters']
    value=lambda c,k:math.log(c['parameters'][k]) if k in keys[:2] else c['parameters'][k]
    bounds=[(min(value(c,k) for c in allc),max(value(c,k) for c in allc)) for k in keys]
    vectors={c['candidate_id']:[(value(c,k)-lo)/(hi-lo) if hi>lo else 0. for k,(lo,hi) in zip(keys,bounds)] for c in accepted}
    chosen=[accepted[0]];remaining=accepted[1:]
    for mass in (.55,.6,.65,.7):
        anchor=next((c for c in remaining if c['parameters']==dict(base,nominal_mass=mass)),None)
        if anchor is not None and len(chosen)<limit:chosen.append(anchor);remaining.remove(anchor)
    if remaining and len(chosen)<limit:
        best=min(remaining,key=lambda c:(-screens[c['candidate_id']]['worst_decay_rate_per_s'],c['candidate_id']));chosen.append(best);remaining.remove(best)
    while remaining and len(chosen)<limit:
        best=min(remaining,key=lambda c:(-min(sum((x-y)**2 for x,y in zip(vectors[c['candidate_id']],vectors[b['candidate_id']])) for b in chosen),c['candidate_id']))
        chosen.append(best);remaining.remove(best)
    return chosen,dict(limit=limit,selected_ids=[c['candidate_id'] for c in chosen],stable_not_simulated_ids=[c['candidate_id'] for c in remaining],
        parameter_keys=list(keys),normalization_bounds=bounds,rule='baseline; nominal-only anchors ascending; fastest decay; farthest parameter distance; lower id ties')

def prepare():
    if pulse.OUT.exists():raise FileExistsError(pulse.OUT)
    previous_path=pulse.ROOT/'outputs/filtered-predictor-2026-11-02/plan.json';previous=pulse.read(previous_path)
    active=pulse.read(pulse.ROOT/'configs/active-second-order-joint.json');p=active['base']['controllers'][1]['parameters']
    training=deepcopy(previous['training'])
    for c in training:c['case_id']+='_'+c['input_sha256'][:12];c['source_role']='observed_development'
    assert len({c['input_sha256'] for c in training})==len({c['case_id'] for c in training})==len(training)==400
    observed=set(previous['observed_input_sha256'])|{c['input_sha256'] for c in training}
    v=default_config();v.update(validation_seeds=[202101,202102,202103,202104],boundary_seed=203991)
    phase=dict(method=pulse.METHOD,candidates=candidates_for(p),validation=validation_cases(v,active,observed))
    plan=dict(schema='nominal-feedback-plan-1.0',active=active,training=training,phases=[phase],observed_input_sha256=sorted(observed),
        protocol_sha256=sha(pulse.PROTOCOL),baseline_config_file='configs/active-second-order-joint.json',baseline_preset_sha256=sha(pulse.ROOT/'configs/active-second-order-joint.json'),
        minimum_decay_rate_per_s=previous['minimum_decay_rate_per_s'],max_new_runs=5208,max_intervals=3600000,screen_shortlist_limit=12,
        source_plan_sha256=sha(previous_path),diagnosis_sha256=sha(pulse.ROOT/'outputs/nominal-model-diagnosis-2026-11-03/summary.json'))
    pulse.OUT.mkdir();atomic_json(pulse.OUT/'plan.json',plan);(pulse.OUT/'protocol.md').write_bytes(pulse.PROTOCOL.read_bytes())
    (pulse.OUT/'runner-source.py').write_bytes(Path(__file__).read_bytes());(pulse.OUT/'phase-runner-source.py').write_bytes((pulse.ROOT/'scripts/refine_pulse_compensation.py').read_bytes())
    return plan

if __name__=='__main__':
    pulse.OUT=pulse.ROOT/'outputs/nominal-feedback-2026-11-03';pulse.METHOD='nominal_feedback';pulse.PROTOCOL=pulse.ROOT/'docs/NOMINAL_FEEDBACK_PROTOCOL.md'
    pulse.budget_shortlist=shortlist;pulse.run(prepare())
