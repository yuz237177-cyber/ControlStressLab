"""Predeclared bounded joint tuning after the three ordered comparisons."""
from copy import deepcopy
import math,random
import run_compensation_study as study
from controlstresslab.experiment import atomic_json,sha
from controlstresslab.refinement import default_config,validation_cases

def main():
    original=study.OUT;study.OUT=study.ROOT/"outputs/compensation-followup-2026-11-02"
    study.PROTOCOL=study.ROOT/"docs/COMPENSATION_FOLLOWUP_PROTOCOL.md"
    if study.OUT.exists():raise FileExistsError(study.OUT)
    study.OUT.mkdir();previous=study.read(original/"plan.json");active=previous["active"]
    baseline=deepcopy(active["base"]["controllers"][1]["parameters"])
    candidates=[dict(candidate_id=0,method="baseline",parameters=baseline,baseline=True)]
    rng=random.Random(151041)
    for i in range(96):
        p=deepcopy(baseline)
        for key,low,high in (("kp",.5,4.),("ki",.2,2.),("kd",1.,4.),("derivative_filter_s",.04,.16)):
            p[key]=math.exp(rng.uniform(math.log(low),math.log(high)))
        p.update(beta=1.,derivative_reference_weight=rng.choice((.5,.75,1.)),dob_bandwidth=rng.choice((3.,4.,6.)),
            dob_gain=rng.choice((0.,.1,.25,.5)),prediction_weight=rng.choice((.5,1.)),nominal_mass=rng.choice((.5,1.)),nominal_damping=.6,nominal_stiffness=4.)
        candidates.append(dict(candidate_id=i+1,method="pid_dob_followup",parameters=p))
    config=default_config();config.update(validation_seeds=[152101,152102,152103,152104],boundary_seed=153991)
    phase=dict(method="pid_dob_followup",candidates=candidates,validation=validation_cases(config,active,set(previous["observed_input_sha256"])))
    plan=dict(schema="compensation-followup-1.0",active=active,training=previous["training"],phases=[phase],observed_input_sha256=previous["observed_input_sha256"],
              protocol_sha256=sha(study.PROTOCOL),preceding_plan_sha256=sha(original/"plan.json"))
    atomic_json(study.OUT/"plan.json",plan);(study.OUT/"protocol.md").write_bytes(study.PROTOCOL.read_bytes())
    study.run_phase(plan,phase)

if __name__=="__main__":main()
