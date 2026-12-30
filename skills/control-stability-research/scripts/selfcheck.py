"""Behaviour checks: slow stable, nonnormal growth, switched instability and certificate scope."""
import json
import math
import numpy as np
from audit_discrete import audit


def main():
    checks=[]
    slow=audit(dict(A=[[.9994423111261969]],dt_s=.02),steps=32,alpha=.2)["models"][0]
    assert slow["state"]=="stable" and not slow["pole_rate_target_met"]
    assert 139<slow["modal_time_scales"]["two_percent_s"]<142
    checks.append("slow stable pole does not meet an independent decay target")
    nonnormal=audit(dict(A=[[.8,8.],[0.,.8]],dt_s=.02),steps=32)["models"][0]
    assert nonnormal["state"]=="stable" and nonnormal["finite_horizon"]["max_power_norm_observed"]>10
    checks.append("stable spectrum can exhibit finite transient amplification")
    a=np.array([[.5,1.],[0.,.5]]);b=a.T
    family=dict(models=[dict(id="a",A=a.tolist(),dt_s=.02,state_labels=["x","y"]),
        dict(id="b",A=b.tolist(),dt_s=.02,state_labels=["x","y"])],common_P=np.eye(2).tolist())
    result=audit(family,steps=16)
    assert result["all_fixed_models_classified_stable"] and result["common_lyapunov"]["state"]=="not_verified"
    assert max(abs(np.linalg.eigvals(b@a)))>1
    checks.append("two stable fixed matrices can have an unstable alternating product")
    valid=dict(models=[dict(A=[[.8]],dt_s=.02,state_labels=["z"]),dict(A=[[.9]],dt_s=.02,state_labels=["z"])],common_P=[[1.]])
    assert audit(valid,steps=8,alpha=.2)["common_lyapunov"]["state"]=="numerically_verified"
    valid["models"][1]["state_labels"]=["different_state"]
    assert audit(valid,steps=8)["common_lyapunov"]["state"]=="not_verified"
    checks.append("common certificate needs consistent coordinate labels")
    assert audit(dict(A=[[1.]],dt_s=.02),steps=4)["models"][0]["state"]=="boundary"
    assert audit(dict(A=[[1.01]],dt_s=.02),steps=4)["models"][0]["state"]=="unstable"
    assert audit(dict(A=[[0.]],dt_s=.02),steps=4)["models"][0]["pole_decay_rate_s_inv"] is None
    assert audit(dict(A=[[0.,1.],[0.,0.]],dt_s=.02),steps=4,alpha=2.)["models"][0]["pole_rate_target_met"]
    checks.append("boundary, unstable and zero-spectrum cases remain distinct")
    bad=[dict(A=[[float("nan")]],dt_s=.02),dict(A=[[.9]],dt_s=0),dict(A=[[.9]],dt_s=.02,state_scale=[0.])]
    for value in bad:
        try:audit(value,steps=4)
        except ValueError:pass
        else:raise AssertionError("invalid input accepted")
    checks.append("invalid matrices, sample times and scales are rejected")
    print(json.dumps(dict(passed=True,checks=checks),indent=2))

if __name__=="__main__":main()
