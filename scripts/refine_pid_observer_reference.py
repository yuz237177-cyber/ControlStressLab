"""Explicit followup: coordinate the reference path at five frozen feedback anchors."""
from copy import deepcopy
from pathlib import Path
import refine_pulse_compensation as pulse
from controlstresslab.experiment import atomic_json,sha
from controlstresslab.refinement import default_config,validation_cases

def prepare():
    if pulse.OUT.exists():raise FileExistsError(pulse.OUT)
    previous=pulse.read(pulse.ROOT/'outputs/pid-observer-joint-2026-11-02/plan.json')
    assert pulse.read(pulse.ROOT/'outputs/pid-observer-joint-2026-11-02/joint_observer_pid/decision.json')['outcome']=='no_development_candidate'
    p=deepcopy(previous['phases'][0]['candidates'][0]['parameters'])
    candidates=[dict(candidate_id=0,method='baseline',parameters=p,baseline=True,anchor_id=0)]
    for anchor in (0,4,8,12,70):
        for weight in (.25,.5,.75,1.):
            params=dict(previous['phases'][0]['candidates'][anchor]['parameters'],derivative_reference_weight=weight)
            if params==p:continue
            candidates.append(dict(candidate_id=len(candidates),method=pulse.METHOD,parameters=params,anchor_id=anchor))
    assert len(candidates)==20
    config=default_config();config.update(validation_seeds=[182101,182102,182103,182104],boundary_seed=183991)
    phase=dict(method=pulse.METHOD,candidates=candidates,validation=validation_cases(config,previous['active'],set(previous['observed_input_sha256'])))
    plan=dict(previous,schema='pid-observer-reference-followup-1.0',phases=[phase],protocol_sha256=sha(pulse.PROTOCOL),
              max_new_runs=5208,max_intervals=3600000,screen_shortlist_limit=24,
              source_plan_sha256=sha(pulse.ROOT/'outputs/pid-observer-joint-2026-11-02/plan.json'))
    pulse.OUT.mkdir();atomic_json(pulse.OUT/'plan.json',plan);(pulse.OUT/'protocol.md').write_bytes(pulse.PROTOCOL.read_bytes())
    (pulse.OUT/'runner-source.py').write_bytes(Path(__file__).read_bytes());(pulse.OUT/'phase-runner-source.py').write_bytes((pulse.ROOT/'scripts/refine_pulse_compensation.py').read_bytes())
    return plan

if __name__=='__main__':
    pulse.OUT=pulse.ROOT/'outputs/pid-observer-reference-2026-11-02';pulse.METHOD='joint_reference_followup';pulse.PROTOCOL=pulse.ROOT/'docs/PID_OBSERVER_REFERENCE_PROTOCOL.md'
    pulse.run(prepare())
