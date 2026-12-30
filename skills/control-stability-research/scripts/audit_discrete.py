"""Inspect supplied autonomous discrete matrices; no controller tuning or nonlinear certification."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import warnings

import numpy as np
from scipy.linalg import solve_discrete_lyapunov


def matrix(value,label):
    a=np.asarray(value,dtype=float)
    if a.ndim!=2 or not 1<=a.shape[0]<=256 or a.shape[0]!=a.shape[1] or not np.isfinite(a).all():
        raise ValueError(label+" needs a finite real square matrix of order 1..256")
    return a


def positive(value,label):
    if type(value) not in (int,float) or not math.isfinite(value) or value<=0:
        raise ValueError(label+" must be positive and finite")
    return float(value)


def symmetric_certificate(a,p,dt,alpha=0.,tol=1e-9):
    p=matrix(p,"P")
    if p.shape!=a.shape:raise ValueError("P and A dimensions differ")
    scale=max(1.,float(np.linalg.norm(p,2)))
    asymmetry=float(np.linalg.norm(p-p.T,2))/scale
    if asymmetry>tol:return dict(state="not_verified",reason="P_not_symmetric",relative_asymmetry=asymmetry)
    p=(p+p.T)/2
    minimum=float(np.linalg.eigvalsh(p)[0])
    if minimum<=tol*scale:return dict(state="not_verified",reason="P_not_numerically_positive_definite",minimum_eigenvalue=minimum)
    gamma=math.exp(-2*alpha*dt)
    propagated=a.T@p@a
    difference=gamma*p-propagated
    margin=float(np.linalg.eigvalsh((difference+difference.T)/2)[0])
    normalized=margin/max(1.,float(np.linalg.norm(gamma*p,2)),float(np.linalg.norm(propagated,2)))
    return dict(state="numerically_verified" if normalized>tol else "not_verified",minimum_P_eigenvalue=minimum,
        normalized_contraction_margin=normalized,alpha_s_inv=alpha,P_condition=float(np.linalg.cond(p)),
        scope="supplied autonomous linear matrix only; numerical inequality check")


def inspect_model(model,*,steps=256,alpha=None,tol=1e-9):
    a=matrix(model.get("A",model.get("closed",{}).get("A")),"A")
    dt=positive(model.get("dt_s"),"dt_s");n=len(a)
    if type(steps) is not int or not 0<=steps<=5000 or max(1,steps)*n**3>80_000_000:
        raise ValueError("reduce --steps or matrix size: finite-horizon work budget exceeded")
    if alpha is not None and (type(alpha) not in (int,float) or not math.isfinite(alpha) or alpha<0 or alpha*dt>50):
        raise ValueError("alpha must be finite, nonnegative and alpha*dt <= 50")
    if not 0<tol<.1:raise ValueError("tolerance out of range")
    scaling=model.get("state_scale")
    if scaling is not None:
        if not isinstance(scaling,list) or len(scaling)!=n:raise ValueError("state_scale dimension differs")
        s=np.array([positive(x,"state_scale") for x in scaling])
        a=(a*s[None,:])/s[:,None]
    values,vectors=np.linalg.eig(a)
    rho=float(max(abs(values)))
    residual=float(np.linalg.norm(a@vectors-vectors*values)/max(1.,np.linalg.norm(a)))
    condition=float(np.linalg.cond(vectors))
    finite_eigen=math.isfinite(rho) and math.isfinite(residual)
    state=("numerically_uncertain" if not finite_eigen or residual>1e-7 else
        "stable" if rho<1-tol else "unstable" if rho>1+tol else "boundary")
    rate=-math.log(rho)/dt if finite_eigen and rho>0 else None
    modal=(dict(e_fold_s=1/rate,two_percent_s=-math.log(.02)/rate) if rate is not None and rate>0 else None)
    power=np.eye(n);maximum=1.;at=0;overflow=False
    with np.errstate(over="ignore",invalid="ignore"):
        for k in range(1,steps+1):
            power=a@power
            if not np.isfinite(power).all():overflow=True;break
            gain=float(np.linalg.norm(power,2))
            if gain>maximum:maximum,at=gain,k
    result=dict(id=str(model.get("id","matrix")),order=n,dt_s=dt,state=state,spectral_radius=rho if math.isfinite(rho) else None,
        eigen_residual=residual if math.isfinite(residual) else None,
        eigenvector_condition=condition if math.isfinite(condition) else None,
        ill_conditioned_eigenvectors=not math.isfinite(condition) or condition>1e8,
        pole_decay_rate_s_inv=rate,modal_time_scales=modal,
        pole_rate_target_met=(bool(state=="stable" and rho<=math.exp(-alpha*dt)) if alpha is not None else None),
        finite_horizon=dict(steps=steps,max_power_norm_observed=maximum,at_step=at,overflowed=overflow,
            interpretation="observed lower bound on all-time amplification, not an all-time upper bound",
            coordinates="declared normalized state" if scaling is not None else "raw supplied coordinates; unit-dependent"),
        individual_lyapunov=dict(state="not_attempted"),
        scope="fixed supplied autonomous linear model; not saturation, continuous-domain or hardware evidence")
    if state=="stable":
        try:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                p=solve_discrete_lyapunov(a.T,np.eye(n))
            check=symmetric_certificate(a,p,dt,0.,tol)
            equation=a.T@p@a-p+np.eye(n)
            check["equation_relative_residual"]=float(np.linalg.norm(equation)/max(1.,np.linalg.norm(p)))
            check["solver_warnings"]=[str(w.message) for w in caught]
            if check["equation_relative_residual"]>1e-7 or caught:check["state"]="not_verified"
            result["individual_lyapunov"]=check
        except (ValueError,np.linalg.LinAlgError,OverflowError) as exc:
            result["individual_lyapunov"]=dict(state="not_verified",reason=type(exc).__name__+": "+str(exc))
    return result,a


def audit(document,*,steps=256,alpha=None,tol=1e-9):
    if not isinstance(document,dict):raise ValueError("input must be a JSON object")
    models=document.get("models",[document])
    if not isinstance(models,list) or not 1<=len(models)<=512 or any(not isinstance(m,dict) for m in models):
        raise ValueError("models must contain 1..512 objects")
    if sum(max(1,steps)*len(m.get("A",m.get("closed",{}).get("A",[])))**3 for m in models)>160_000_000:
        raise ValueError("matrix-family work budget exceeded")
    inspected=[inspect_model(m,steps=steps,alpha=alpha,tol=tol) for m in models]
    reports=[x[0] for x in inspected]
    common=dict(state="not_provided",scope="finite supplied family only")
    if "common_P" in document:
        labels=[m.get("state_labels") for m in models]
        valid_labels=all(isinstance(x,list) and len(x)==reports[i]["order"] and len(set(x))==len(x)
            and all(isinstance(y,str) and y for y in x) for i,x in enumerate(labels))
        scales=[m.get("state_scale") for m in models]
        if not valid_labels or any(x!=labels[0] for x in labels) or any(x!=scales[0] for x in scales):
            common=dict(state="not_verified",reason="shared_state_coordinate_contract_missing_or_mismatched")
        else:
            checks=[symmetric_certificate(a,document["common_P"],m["dt_s"],alpha or 0.,tol) for m,(_,a) in zip(models,inspected)]
            common=dict(state="numerically_verified" if all(x["state"]=="numerically_verified" for x in checks) else "not_verified",
                checks=checks,scope="finite supplied family in declared common coordinates; does not verify physical family enclosure")
    return dict(models=reports,common_lyapunov=common,all_fixed_models_classified_stable=all(r["state"]=="stable" for r in reports),
        distinction="individual stability does not imply arbitrary switching or continuous-parameter robustness")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input",type=Path,required=True);p.add_argument("--output",type=Path)
    p.add_argument("--steps",type=int,default=256);p.add_argument("--alpha",type=float)
    args=p.parse_args()
    try:
        if args.input.stat().st_size>8_000_000:raise ValueError("input exceeds 8 MB")
        result=audit(json.loads(args.input.read_text(encoding="utf-8-sig")),steps=args.steps,alpha=args.alpha)
        result["input_sha256"]=hashlib.sha256(args.input.read_bytes()).hexdigest()
        text=json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)
        if args.output:
            args.output.parent.mkdir(parents=True,exist_ok=True)
            with args.output.open("x",encoding="utf8") as stream:stream.write(text+"\n")
        else:print(text)
    except (ValueError,FileExistsError,KeyError,TypeError,OSError) as exc:p.error(str(exc))

if __name__=="__main__":main()
