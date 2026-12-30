"""Separately predeclared, bounded joint PID/observer refinement."""
from copy import deepcopy
import itertools,math,random
import refine_pulse_compensation as pulse
from controlstresslab.experiment import atomic_json,sha
from controlstresslab.refinement import default_config,validation_cases

def prepare():
    if pulse.OUT.exists():raise FileExistsError(pulse.OUT)
    previous=pulse.read(pulse.ROOT/'outputs/pulse-compensation-2026-11-02/plan.json')
    active=deepcopy(previous['active']);p=active['base']['controllers'][1]['parameters']
    candidates=[dict(candidate_id=0,method='baseline',parameters=deepcopy(p),baseline=True)]
    for kd,ki,gain in itertools.product((1.,1.3,1.6,2.),(1.,1.25,1.6,2.),(.25,.5,.75,1.)):
        params=dict(p,kd=p['kd']*kd,ki=p['ki']*ki,dob_gain=gain,derivative_filter_s=p['derivative_filter_s']*math.sqrt(kd))
        if params==p:continue
        candidates.append(dict(candidate_id=len(candidates),method=pulse.METHOD,parameters=params,source='structured'))
    assert len(candidates)==64
    rng=random.Random(171041)
    for i in range(32):
        params=deepcopy(p)
        for key,lo,hi in (('kp',.8,2.4),('ki',.6,1.8),('kd',3.,7.),('derivative_filter_s',.08,.18)):
            params[key]=math.exp(rng.uniform(math.log(lo),math.log(hi)))
        params.update(dob_bandwidth=rng.choice((4.,6.,8.)),dob_gain=rng.choice((.25,.5,.75)),
                      nominal_mass=rng.choice((.5,.65,.75)),derivative_reference_weight=rng.choice((.25,.5,.75)))
        candidates.append(dict(candidate_id=len(candidates),method=pulse.METHOD,parameters=params,source='local_random'))
    assert len(candidates)==96
    config=default_config();config.update(validation_seeds=[172101,172102,172103,172104],boundary_seed=173991)
    phase=dict(method=pulse.METHOD,candidates=candidates,validation=validation_cases(config,active,set(previous['observed_input_sha256'])))
    plan=dict(schema='pid-observer-joint-plan-1.0',active=active,training=previous['training'],phases=[phase],
              observed_input_sha256=previous['observed_input_sha256'],protocol_sha256=sha(pulse.PROTOCOL),
              baseline_preset_sha256=sha(pulse.ROOT/'configs/active-second-order-observer.json'),
              minimum_decay_rate_per_s=previous['minimum_decay_rate_per_s'],max_new_runs=6168,max_intervals=4176000,
              screen_shortlist_limit=24,source_plan_sha256=sha(pulse.ROOT/'outputs/pulse-compensation-2026-11-02/plan.json'))
    pulse.OUT.mkdir();atomic_json(pulse.OUT/'plan.json',plan)
    (pulse.OUT/'protocol.md').write_bytes(pulse.PROTOCOL.read_bytes());(pulse.OUT/'runner-source.py').write_bytes(__import__('pathlib').Path(__file__).read_bytes())
    (pulse.OUT/'phase-runner-source.py').write_bytes((pulse.ROOT/'scripts/refine_pulse_compensation.py').read_bytes())
    return plan

if __name__=='__main__':
    pulse.OUT=pulse.ROOT/'outputs/pid-observer-joint-2026-11-02';pulse.METHOD='joint_observer_pid';pulse.PROTOCOL=pulse.ROOT/'docs/PID_OBSERVER_JOINT_PROTOCOL.md'
    pulse.run(prepare())
