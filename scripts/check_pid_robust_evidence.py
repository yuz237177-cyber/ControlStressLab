"""Independent SciPy/raw-data audit; no product imports. Python 3.9 compatible."""
import csv
import hashlib
import json
import math
from pathlib import Path
import platform
import sys
import numpy as np
import scipy
from scipy.signal import dlsim
from check_tuning_evidence import check_pid
from check_refinement_evidence import audit as audit_selection
from check_pid_paper_evidence import channels,physical_matrix,physical_plant,noise_frequency

ROOT=Path(__file__).resolve().parents[1]

def read(path):return json.loads(Path(path).read_text(encoding="utf8"))

def audit_stage(folder):
    assert read(folder/"status.json")["artifacts_complete"],str(folder)
    for name,h in read(folder/"checksums.json").items():assert hashlib.sha256((folder/name).read_bytes()).hexdigest()==h,name
    records=read(folder/"results.json");largest=0.
    for r in records:
        assert r["metrics"]["status"]=="completed"
        with (folder/r["trace_file"]).open(encoding="utf8",newline="") as f:
            rows=[{k:float(v) if v else "" for k,v in x.items() if k not in ("action_taken","transition_completed")} for x in csv.DictReader(f)]
        payload=read(folder/r["input_file"])["payload"];check_pid(rows,r,payload)
        dt=r["scenario"]["dt_s"];p=r["run_config"]["plant"]
        ad,bd=physical_plant(p["mass_kg"],p["damping_N_s_m"],p["stiffness_N_m"],dt)
        inputs=np.array([((x["applied_input"] or 0.)+x["disturbance"]) for x in rows])
        y=dlsim((ad,bd,np.array([[1.,0.]]),np.zeros((1,1)),dt),inputs,x0=[p["initial_output"],p["initial_velocity_m_s"]])[1][:,0]
        error=float(max(abs(y-np.array([x["output"] for x in rows]))))
        assert error<1e-8,(r["case_id"],error);largest=max(largest,error)
        window=[x for x in rows if x["time_s"]>=r["scenario"]["evaluation_start_s"]-1e-12 and x["interval_s"]>0]
        span=sum(x["interval_s"] for x in window)
        values=dict(normalized_rmse=math.sqrt(sum((x["reference"]-x["output"])**2*x["interval_s"] for x in window)/span)/r["reference_scale"],
            saturation_fraction=sum(x["interval_s"] for x in window if abs(x["requested_input"]-x["applied_input"])>1e-10)/span,
            input_variation_rate=sum(abs(b["applied_input"]-a["applied_input"]) for a,b in zip(window,window[1:]))/(r["input_limit"]*(r["scenario"]["duration_s"]-r["scenario"]["evaluation_start_s"])))
        for key,value in values.items():assert math.isclose(value,r["metrics"][key],rel_tol=1e-10,abs_tol=1e-11),(r["case_id"],key)
    return dict(records=len(records),max_plant_replay_error=largest,passed=True)

def audit_profile(profile,p,physical):
    theta=np.unique(np.r_[np.geomspace(1e-7,np.pi,32769),np.linspace(1e-7,np.pi,32769)])
    errors=[]
    for row in profile["points"]:
        mass=row["mass_kg"];delay=round(row["delay_s"]/.02)
        independent=channels(mass,delay,p,.02,physical,theta)
        for key,name in (("Ms","S"),("Mt","T")):
            dense=float(max(abs(independent[name])))
            # A refined numerical peak should dominate this separate dense observation,
            # and agree closely; neither check certifies a global upper bound.
            assert row[key]+1e-8>=dense,(mass,delay,key,row[key],dense)
            assert (row[key]-dense)/(1+dense)<1e-4,(mass,delay,key)
            peak=row["frequency"]["peaks"][name]
            at=channels(mass,delay,p,.02,physical,np.array([peak["theta_rad_sample"]]))[name][0] if peak["theta_rad_sample"]>0 else (0. if name=="S" else 1.)
            errors.append(abs(abs(at)-peak["value"]));assert errors[-1]<1e-8
        a=physical_matrix(mass,delay,p,.02,physical);rho=float(max(abs(np.linalg.eigvals(a))))
        assert abs(-math.log(rho)/.02-row["decay_rate_per_s"])<1e-8
        _,delta=noise_frequency(mass,delay,p,.02,physical)
        predicted=.005*delta*math.sqrt(2/math.pi)/(5*.02)
        assert abs(predicted-row["noise_variation_per_s"])<1e-8
    return dict(points=len(profile["points"]),max_peak_value_difference=max(errors),passed=True,
        scope="independent dense numerical peaks, physical ZOH/internal poles and noise quadrature; not an all-frequency certificate")

def main(root):
    out=root/"independent-audit.json"
    if out.exists():raise FileExistsError(out)
    stages={}
    for name in ("counterfactuals","search","recovery-development","validation","recovery-final","scope-final"):
        folder=root/name
        if folder.exists():stages[name]=audit_stage(folder)
    selection=None
    if (root/"validation/results.json").exists():selection=audit_selection(root/"search",root/"validation")
    models={}
    s=read(root/"search/selection.json") if (root/"search/selection.json").exists() else None
    if s:
        baseline_path=root/"baseline-robustness.json"
        if not baseline_path.exists():baseline_path=ROOT/"outputs/pid-robust-refinement-r1/baseline-robustness.json"
        models["baseline"]=audit_profile(read(baseline_path),s["baseline"]["parameters"],s["active"]["base"]["plant"])
        models["candidate"]=audit_profile(read(root/f"finalist-{s['candidate']['candidate_id']}-profile.json"),s["candidate"]["parameters"],s["active"]["base"]["plant"])
    result=dict(passed=True,environment=dict(python=platform.python_version(),numpy=np.__version__,scipy=scipy.__version__),
        stages=stages,total_new_research_runs=sum(x["records"] for x in stages.values()),selection=selection,models=models,
        scope="independent PID recursion/metrics, held-input physical replays, frozen pairing/ranking and finite linear-model checks")
    out.write_text(json.dumps(result,indent=2,allow_nan=False),encoding="utf8");print(json.dumps({k:v for k,v in result.items() if k not in ('stages','selection','models')}))

if __name__=="__main__":main(Path(sys.argv[1]))
