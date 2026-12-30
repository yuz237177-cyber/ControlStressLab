"""Discrete stationary white-noise action audit; not a nonlinear performance bound."""
import argparse
import json
import math
from pathlib import Path
import numpy as np
from scipy.linalg import solve_discrete_lyapunov


def audit(model, noise_std=1., input_limit=1.):
    closed=model.get("closed",model)
    a,b,c,d=(np.asarray(closed[k],dtype=float) for k in ("A","B","C","D"))
    dt=model["dt_s"]
    if a.ndim!=2 or not 0<len(a)<=128 or a.shape[0]!=a.shape[1]:raise ValueError("A needs 1..128 states")
    if b.ndim!=2 or c.ndim!=2 or d.ndim!=2 or b.shape[0]!=len(a) or c.shape[1]!=len(a) or d.shape!=(len(c),b.shape[1]):raise ValueError("incompatible state-space dimensions")
    if not all(np.isfinite(v).all() for v in (a,b,c,d)):raise ValueError("nonfinite model")
    if any(not math.isfinite(v) for v in (dt,noise_std,input_limit)) or dt<=0 or noise_std<0 or input_limit<=0:raise ValueError("invalid dt, noise or limit")
    inputs=model.get("input_order",["noise"])
    outputs=model.get("output_order",["requested_input"])
    ni=inputs.index("measurement_noise_before_delay") if "measurement_noise_before_delay" in inputs else inputs.index("noise")
    ui=outputs.index("requested_input")
    bn=b[:,[ni]];cu=c[[ui],:];du=d[ui,ni]
    radius=float(max(abs(np.linalg.eigvals(a))))
    if radius>=1.-1e-8:raise ValueError("stationary covariance requires resolved strict internal stability")
    p=solve_discrete_lyapunov(a,bn@bn.T,method="bilinear")
    p=(p+p.T)/2
    residual=float(np.linalg.norm(a@p@a.T-p+bn@bn.T)/max(1.,np.linalg.norm(p)))
    if residual>1e-8 or min(np.linalg.eigvalsh(p)) < -1e-9*max(1.,np.linalg.norm(p)):raise ValueError("covariance unresolved")
    variance=float((cu@p@cu.T).item()+du*du)
    lag=float((cu@a@p@cu.T).item()+(cu@bn).item()*du)
    delta=2*(variance-lag)
    if min(variance,delta)<-1e-9*max(1.,variance):raise ValueError("negative variance beyond roundoff")
    variance=max(0.,variance);delta=max(0.,delta)
    return dict(spectral_radius=radius,relative_covariance_residual=residual,
        input_sigma_gain=math.sqrt(variance),increment_sigma_gain=math.sqrt(delta),
        noise_std=noise_std,input_limit=input_limit,dt_s=dt,
        predicted_normalized_noise_variation_per_s=noise_std*math.sqrt(delta)*math.sqrt(2/math.pi)/(input_limit*dt),
        assumptions="fixed stable linear system; independent Gaussian sampled noise; stationary unsaturated action; excludes reference/disturbance/startup; not a requirement guarantee")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    p.add_argument("--noise-std",type=float,default=1.);p.add_argument("--input-limit",type=float,default=1.)
    args=p.parse_args()
    value=audit(json.loads(args.input.read_text(encoding="utf8")),args.noise_std,args.input_limit)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open("x",encoding="utf8") as f:json.dump(value,f,indent=2,allow_nan=False)
    print(json.dumps(value))
