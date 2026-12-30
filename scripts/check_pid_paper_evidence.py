"""Independent physical ZOH, PID poles, frequency noise and long-regression audit.

Never imports product modules. Compatible with the independent Python3.9 setup.
"""
import argparse
import csv
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import platform
import numpy as np
import scipy
from scipy.linalg import solve_discrete_lyapunov
from scipy.optimize import linear_sum_assignment
from scipy.signal import cont2discrete
from check_refinement_poles import internal
from check_tuning_evidence import check_pid


def read(path):return json.loads(path.read_text(encoding="utf8"))


@lru_cache(maxsize=256)
def physical_plant(mass,damping,stiffness,dt):
    a=np.array([[0.,1.],[-stiffness/mass,-damping/mass]])
    b=np.array([[0.],[1./mass]])
    ad,bd,_,_,_=cont2discrete((a,b,np.array([[1.,0.]]),np.zeros((1,1))),dt)
    return ad,bd


def physical_matrix(mass,delay,p,dt,physical):
    original=internal(mass,delay,p,dt,physical)
    weight=p.get("derivative_reference_weight",0.)
    if not weight:return original
    assert p["ki"]>0 and p["kd"]>0 and p["derivative_filter_s"]>0
    a=np.zeros((len(original)+2,len(original)+2));a[:-2,:-2]=original
    alpha=math.exp(-dt/p["derivative_filter_s"])
    _,bd=physical_plant(mass,physical["damping_N_s_m"],physical["stiffness_N_m"],dt)
    a[:2,-2]=bd[:,0]*(-p["kd"]*weight*(1-alpha)/dt)
    a[:2,-1]=bd[:,0]*(p["kd"]*weight*alpha)
    a[-1,-2]=-(1-alpha)/dt;a[-1,-1]=alpha
    return a


def channels(mass,delay,p,dt,physical,theta):
    ad,bd=physical_plant(mass,physical["damping_N_s_m"],physical["stiffness_N_m"],dt)
    z=np.exp(1j*theta);q=1/z
    gu=((z-ad[1,1])*bd[0,0]+ad[0,1]*bd[1,0])/((z-ad[0,0])*(z-ad[1,1])-ad[0,1]*ad[1,0])
    alpha=math.exp(-dt/p["derivative_filter_s"])
    integ=p["ki"]*dt/(1-q);deriv=p["kd"]*(1-alpha)*(1-q)/(dt*(1-alpha*q))
    cy=p["kp"]+integ+deriv
    cr=p["kp"]*p.get("beta",1.)+integ+p.get("reference_feedforward_gain",0.)+p.get("derivative_reference_weight",0.)*deriv
    loop=gu*cy*q**delay;s=1/(1+loop)
    return dict(L=loop,S=s,T=loop*s,Y_R=gu*cr*s,Y_D=gu*s,Y_N=-loop*s,U_N=-cy*q**delay*s,
                loop_without_delay=gu*cy)


def noise_frequency(mass,delay,p,dt,physical):
    theta=(np.arange(16384)+.5)*np.pi/16384
    u=channels(mass,delay,p,dt,physical,theta)["U_N"]
    return math.sqrt(float(np.mean(abs(u)**2))),math.sqrt(float(np.mean(abs((1-np.exp(-1j*theta))*u)**2)))


def audit_long(folder):
    for name,h in read(folder/"checksums.json").items():assert hashlib.sha256((folder/name).read_bytes()).hexdigest()==h
    records=read(folder/"results.json")
    checked=[]
    for r in records:
        with (folder/r["trace_file"]).open(encoding="utf8",newline="") as f:raw=list(csv.DictReader(f))
        rows=[{k:(float(v) if v else "") for k,v in row.items() if k not in ("action_taken","transition_completed")} for row in raw]
        payload=read(folder/r["input_file"])["payload"]
        check_pid(rows,r,payload)
        assert r["metrics"]["status"]=="completed"
        tail=max(abs(x["reference"]-x["output"]) for x in rows if x["time_s"]>=110.)
        summary=read(folder/"summary.json")["cases"]
        saved=next(x for x in summary if x["case_id"]==r["case_id"])
        assert math.isclose(tail,saved["final_10s_max_abs_error"],abs_tol=1e-15)
        if "recovery_after_release_s" in saved:
            release=0. if r["family"]=="initial_offset" else 3.
            outside=[x["time_s"] for x in rows if x["time_s"]>=release and abs(x["reference"]-x["output"])>.01]
            entry=max(outside)+.02 if outside and max(outside)<119.98 else release if not outside else None
            assert saved["recovery_after_release_s"]==(entry-release if entry is not None else None)
        checked.append(saved)
    return checked


def main(root,output):
    if output.exists():raise FileExistsError(output)
    selection=read(root/"search/selection.json");base=selection["active"]["base"];physical=base["plant"];dt=base["conditions"]["dt_s"]
    models=read(root/"linear-models.json")
    assert models["selection_sha256"]==hashlib.sha256((root/"search/selection.json").read_bytes()).hexdigest()
    pole_error=frequency_error=noise_error=0.;point_models=[];certificates=[]
    for entry in models["entries"]:
        p=entry["model"]["parameters"];delay=round(entry["delay_s"]/dt)
        a=physical_matrix(entry["mass_kg"],delay,p,dt,physical)
        eigen=np.linalg.eigvals(a);product=np.linalg.eigvals(entry["model"]["closed"]["A"])
        assert len(eigen)==len(product)
        i,j=linear_sum_assignment(abs(eigen[:,None]-product[None,:]));error=float(max(abs(eigen[i]-product[j])))
        pole_error=max(pole_error,error);assert error<1e-6
        radius=float(max(abs(eigen)));assert radius<1.-1e-8
        point_models.append((entry,a,-math.log(radius)/dt))
        wanted=channels(entry["mass_kg"],delay,p,dt,physical,np.array(models["omega_rad_s"])*dt)
        for key,values in wanted.items():
            saved=np.array([complex(z["real"],z["imag"]) for z in entry["frequency"][key]])
            error=float(max(abs(values-saved)/(1+abs(values))));frequency_error=max(frequency_error,error);assert error<1e-9
        sigma,delta=noise_frequency(entry["mass_kg"],delay,p,dt,physical)
        for value,key in ((sigma,"input_sigma_gain"),(delta,"increment_sigma_gain")):
            error=abs(value-entry["noise"][key])/max(1.,value);noise_error=max(noise_error,error);assert error<1e-4
    rates={role:min(rate for entry,a,rate in point_models if entry["role"]==role) for role in ("baseline","candidate")}
    assert rates["candidate"]>=2*rates["baseline"]-1e-10
    for entry,a,rate in point_models:
        delay=round(entry["delay_s"]/dt);p=entry["model"]["parameters"]
        scales=np.array([.5,.5,5.,.5,.5]+[.5]*delay+([.5,.5] if p.get("derivative_reference_weight",0.) else []))
        normalized=a*scales[None,:]/scales[:,None]
        alpha=rates[entry["role"]]/2.;q=math.exp(-alpha*dt);ap=normalized/q
        raw=solve_discrete_lyapunov(ap.T,np.eye(len(a)),method="bilinear");symmetry=float(np.linalg.norm(raw-raw.T)/np.linalg.norm(raw));p=(raw+raw.T)/2
        norm=np.linalg.norm(p,2);residual=float(np.linalg.norm(ap.T@p@ap-p+np.eye(len(a)))/max(1.,np.linalg.norm(p)))
        eig_p=np.linalg.eigvalsh(p);margin=q*q*p-normalized.T@p@normalized
        min_margin=float(min(np.linalg.eigvalsh((margin+margin.T)/2))/norm)
        assert symmetry<1e-8 and residual<1e-8 and min(eig_p)/norm>1e-10 and min_margin>1e-10
        certificates.append(dict(role=entry["role"],mass_kg=entry["mass_kg"],delay_s=entry["delay_s"],state_scale=scales.tolist(),
            state_order="position, velocity, integral, previous_measurement, filtered_derivative, delay_history, optional(previous_reference, reference_derivative)",
            alpha_per_s=alpha,P=p.tolist(),relative_residual=residual,min_margin_relative=min_margin,condition_number=float(max(eig_p)/min(eig_p))))
    screen=read(root/"search/stability-screen.json");screen_noise_error=0.;screen_points=0
    for feedback in screen["candidates"]:
        p=feedback["parameters"]
        for point in feedback["points"]:
            sigma,delta=noise_frequency(point["mass_kg"],round(point["delay_s"]/dt),p,dt,physical)
            error=max(abs(sigma-point["input_sigma_gain"])/max(1.,sigma),abs(delta-point["increment_sigma_gain"])/max(1.,delta))
            assert error<1e-4;screen_noise_error=max(screen_noise_error,error);screen_points+=1
    long_counts={}
    long_values={}
    for stage in ("initial-screen","pulse-development","recovery","diagnostics"):
        if (root/stage/"results.json").exists():
            long_values[stage]=audit_long(root/stage);long_counts[stage]=len(long_values[stage])
    assessed=read(root/"search/summary.json")["candidates"];records=read(root/"search/results.json")
    def violations(cid,metric):return sum(any(x["metric"]==metric for x in r["issues"]) for r in records if r["candidate_id"]==cid)
    good=[]
    for candidate in assessed[1:]:
        cid=candidate["candidate_id"]
        ok=candidate["score"][0]==0 and candidate["score"][1]<=assessed[0]["score"][1] and all(violations(cid,m)<=violations(0,m) for m in ("saturation_fraction","input_variation_rate"))
        if "pulse-development" in long_values:
            group=[x for x in long_values["pulse-development"] if x["candidate_id"]==cid]
            baseline_worst=max(x["recovery_after_release_s"] for x in long_values["pulse-development"] if x["candidate_id"]==0)
            ok=ok and all(x["completed"] and x["recovery_after_release_s"] is not None and x["final_10s_max_abs_error"]<=.01 for x in group) and max(x["recovery_after_release_s"] or 0. for x in group)<=baseline_worst
        if ok:good.append(cid)
    assert set(good)==set(selection["eligible_candidate_ids"])
    result=dict(passed=True,environment=dict(python=platform.python_version(),numpy=np.__version__,scipy=scipy.__version__),
        selection_sha256=models["selection_sha256"],full_internal_models=len(point_models),max_matched_pole_difference=pole_error,
        max_frequency_relative_difference=frequency_error,max_covariance_frequency_difference=noise_error,
        independently_integrated_screen_points=screen_points,max_screen_noise_difference=screen_noise_error,
        decay_rate_per_s=rates,decay_ratio=rates["candidate"]/rates["baseline"],long_pid_metric_checks=long_counts,
        per_point_lyapunov=certificates,scope="fixed finite unsaturated models plus finite nonlinear traces; separate P per point; no global, continuous-mass or time-varying-delay guarantee",
        script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    output.write_text(json.dumps(result,indent=2,allow_nan=False),encoding="utf8")
    print(json.dumps({k:v for k,v in result.items() if k!="per_point_lyapunov"}))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();main(a.root,a.output)
