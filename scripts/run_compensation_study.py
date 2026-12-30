"""Ordered, frozen comparison of predictive DOB-PID, LADRC and lead/lag PID."""
from copy import deepcopy
from dataclasses import asdict
import itertools,json,math
from pathlib import Path
import sys
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"src"),str(ROOT/"skills/control-stability-research/scripts")]
from controlstresslab import analysis_artifacts as artifacts
from controlstresslab.benchmark_design import controller_for
from controlstresslab.cli import write_csv
from controlstresslab.coverage import COLUMN_MAP,neutral_metrics
from controlstresslab.compensation_model import linearize
from controlstresslab.experiment import atomic_json,read_trace,sha,scenario_for,plant_for_config,spec_for_config
from controlstresslab.refinement import validation_cases,default_config,select,comparison
from controlstresslab.tuning import source_snapshot
from controlstresslab.tuning_objectives import checks
from controlstresslab.tuning_protocol import input_payload,digest
from refine_second_order_decay import recovery_cases

OUT=ROOT/"outputs/compensation-study-2026-11-02"
PROTOCOL=ROOT/"docs/COMPENSATION_STUDY_PROTOCOL.md"

def read(p):return json.loads(Path(p).read_text(encoding="utf8"))

def algorithm_name(candidate):return "LADRC" if candidate["method"]=="ladrc" else "PID_aw"

def value_for(value,candidate):
    v=deepcopy(value);name=algorithm_name(candidate)
    next(x for x in v["controllers"] if x["name"]==name)["parameters"]=deepcopy(candidate["parameters"])
    v["selected_controllers"]=[name]
    return v

def screen(base,candidate):
    points=[(.5,15),(1.8,15),(.5,0),(1.8,0)]
    points += [(m,d) for m in (.5,.825,1.15,1.475,1.8) for d in range(16) if (m,d) not in points]
    rows=[]
    for mass,delay in points:
        v=value_for(base,candidate);v["plant"]["mass_kg"]=mass;v["conditions"]["measurement_delay_s"]=delay*.02
        model=linearize(v,algorithm_name(candidate));a=np.array(model["closed"]["A"]);eigen=np.linalg.eigvals(a);rho=float(max(abs(eigen)))
        rows.append(dict(mass_kg=mass,delay_s=delay*.02,spectral_radius=rho,decay_rate_per_s=-math.log(rho)/.02))
        if not rho<1-1e-8:return dict(passed=False,points=rows,reason="non-Schur full internal model")
    return dict(passed=True,points=rows,worst_decay_rate_per_s=min(x["decay_rate_per_s"] for x in rows))

def stage(folder,active,cases,candidates,kind,selection_sha=None):
    if len({case['case_id'] for case in cases})!=len(cases):
        raise ValueError('case_id must be unique before writing evidence')
    if len({c['candidate_id'] for c in candidates})!=len(candidates):
        raise ValueError('candidate_id must be unique before writing evidence')
    config=dict(schema="compensation-evidence-1.0",active=active,kind=kind,protocol_sha256=sha(PROTOCOL),selection_sha256=selection_sha)
    folder,manifest=artifacts.begin(folder,"compensation-evidence-1.0",config,len(cases)*len(candidates));records=[]
    for name in ("inputs","runs","observer"):(folder/name).mkdir()
    atomic_json(folder/"config.json",config);atomic_json(folder/"plan.json",dict(cases=cases,candidates=candidates));source_snapshot(folder)
    try:
        for case in cases:
            s=scenario_for(case["run_config"]);spec=dict(spec_for_config(case["run_config"]),scale=case["run_config"]["conditions"]["reference_scale"],limit=s.voltage_limit)
            input_file=f"inputs/{case['case_id']}.json"
            atomic_json(folder/input_file,dict(scenario=asdict(s),noise=s.noise_sequence(),payload=input_payload(case["run_config"]),units=spec["units"]))
            for candidate in candidates:
                name=algorithm_name(candidate);v=value_for(case["run_config"],candidate);controller=controller_for(name,candidate["parameters"])
                from controlstresslab.simulation import simulate
                run=simulate(plant_for_config(v),controller,s)
                m=neutral_metrics(run,spec);m["input_variation_rate"]=None if m["normalized_input_variation"] is None else m["normalized_input_variation"]/(s.duration_s-s.evaluation_start_s)
                cid=candidate["candidate_id"];case_id=f"c{cid}_{case['case_id']}";trace=f"runs/{case_id}.csv"
                write_csv(folder/trace,[{new:row[old] for new,old in COLUMN_MAP.items()} for row in run.rows])
                record=dict(case_id=case_id,candidate_id=cid,subset="search" if kind=="development" else kind,method=candidate["method"],
                    model_name="second_order",controller_name=name,run_config=v,scenario=asdict(s),plant=run.plant,controller=run.controller,
                    family=case["family"],point=case["point"],seed=case["seed"],condition_index=case["condition_index"],input_index=case["input_index"],
                    stimulus_sha256=case["input_sha256"],contract_sha256=case["contract_sha256"],input_file=input_file,input_sha256=sha(folder/input_file),
                    trace_file=trace,trace_file_sha256=sha(folder/trace),metrics=m,issues=checks(m,active["thresholds"]),reference_scale=spec["scale"],input_limit=s.voltage_limit,units=spec["units"])
                record["requirement"]="met" if not record["issues"] else record["issues"][0]["kind"]
                if hasattr(controller,"_observer_log"):
                    observer_file=f"observer/{case_id}.csv";write_csv(folder/observer_file,controller._observer_log);record["observer_file"]=observer_file
                atomic_json(folder/f"runs/{case_id}.json",record);records.append(record)
            artifacts.checkpoint(folder,manifest,records,sum(r["metrics"]["status"]!="completed" for r in records))
        atomic_json(folder/"summary.json",dict(kind=kind,runs=len(records),methods=sorted({r["method"] for r in records}),selection_sha256=selection_sha))
        artifacts.finish(folder,manifest,records,sum(r["metrics"]["status"]!="completed" for r in records))
    except BaseException as exc:
        artifacts.interrupted(folder,manifest,records,0,exc);raise
    return records

def recovery_summary(folder,cases,records):
    rows=[]
    for r in records:
        case=next(x for x in cases if r["case_id"]==f"c{r['candidate_id']}_{x['case_id']}");release=case.get("release_s",0.)
        trace=read_trace(folder,r);end=r["scenario"]["duration_s"];dt=r["scenario"]["dt_s"]
        outside=[x["time_s"] for x in trace if x["time_s"]>=release and abs(x["reference"]-x["output"])>.01]
        entry=max(outside)+dt if outside and max(outside)<end-dt else release if not outside else None
        rows.append(dict(case_id=r["case_id"],candidate_id=r["candidate_id"],family=r["family"],point=r["point"],completed=r["metrics"]["status"]=="completed",
            recovery_after_release_s=None if entry is None else entry-release,final_10s_max_abs_error=max(abs(x["reference"]-x["output"]) for x in trace if x["time_s"]>=end-10)))
    return rows

def scope_cases(active):
    from controlstresslab.active_design import make_case
    cases=[]
    for delay in (0.,.3):
        for kind in ("constant_positive","constant_negative","stiffness_under","stiffness_over"):
            c=deepcopy(active);b=c["base"];b["conditions"].update(duration_s=120.,noise_std=0.)
            b["disturbance"].update(kind="step",amplitude=(1. if kind.endswith("positive") else -1.) if kind.startswith("constant") else 0.,start_s=2.)
            b["plant"]["stiffness_N_m"]=3.2 if kind=="stiffness_under" else 4.8 if kind=="stiffness_over" else 4.
            case=make_case(c,{"conditions.measurement_delay_s":delay},74991,f"scope_{len(cases):03d}")
            case.update(family=kind,condition_index=len(cases));cases.append(case)
    return cases

def build_plan():
    if OUT.exists():raise FileExistsError("Preserve previous compensation study")
    OUT.mkdir()
    active=read(ROOT/"configs/active-second-order-pid-papers.json");baseline=active["base"]["controllers"][1]["parameters"]
    training=read(ROOT/"outputs/pid-robust-refinement-r2/search/plan.json")["training"]
    observed=set(read(ROOT/"outputs/pid-robust-refinement-r1/search/plan.json")["observed_input_sha256"])
    observed.update(r["stimulus_sha256"] for r in read(ROOT/"outputs/pid-robust-refinement-r1/validation/results.json"))
    phases=[]
    for method,seeds,boundary in (("pid_dob",[122101,122102,122103,122104],123991),("ladrc",[132101,132102,132103,132104],133991),("lead_lag",[142101,142102,142103,142104],143991)):
        candidates=[dict(candidate_id=0,method="baseline",parameters=baseline,baseline=True)]
        if method=="pid_dob":
            for bandwidth,gain,prediction in itertools.product((2.,4.,6.,8.,10.,12.),(.5,1.),(0.,.5,1.)):
                p=dict(baseline,dob_bandwidth=bandwidth,dob_gain=gain,prediction_weight=prediction,nominal_mass=1.,nominal_damping=.6,nominal_stiffness=4.)
                candidates.append(dict(candidate_id=len(candidates),method=method,parameters=p))
            candidates.append(dict(candidate_id=len(candidates),method=method,parameters=dict(baseline,dob_bandwidth=6.,dob_gain=0.,prediction_weight=1.,nominal_mass=1.,nominal_damping=.6,nominal_stiffness=4.),ablation="prediction_only"))
        elif method=="ladrc":
            for wc,wo,b0 in itertools.product((1.,2.,3.),(3.,6.,9.),(.7,1.,1.5,2.)):
                candidates.append(dict(candidate_id=len(candidates),method=method,parameters=dict(relative_degree=2,b0=b0,control_bandwidth=wc,observer_bandwidth=wo)))
        else:
            for lag,ratio in itertools.product((.03,.06,.12,.24,.48),(.5,.75,1.25,1.5,2.,3.)):
                candidates.append(dict(candidate_id=len(candidates),method=method,parameters=dict(baseline,lead_time_s=lag*ratio,lag_time_s=lag)))
        config=default_config();config.update(validation_seeds=seeds,boundary_seed=boundary)
        phases.append(dict(method=method,candidates=candidates,validation=validation_cases(config,active,observed)))
    plan=dict(schema="ordered-compensation-study-1.0",active=active,training=training,phases=phases,observed_input_sha256=sorted(observed),
        protocol_sha256=sha(PROTOCOL),baseline_config_sha256=sha(ROOT/"configs/active-second-order-pid-papers.json"),
        source_training_plan_sha256=sha(ROOT/"outputs/pid-robust-refinement-r2/search/plan.json"))
    atomic_json(OUT/"plan.json",plan);(OUT/"protocol.md").write_bytes(PROTOCOL.read_bytes());(OUT/"study-source.py").write_bytes(Path(__file__).read_bytes())
    return plan

def run_phase(plan,phase):
    method=phase["method"];root=OUT/method
    if root.exists():raise FileExistsError(root)
    root.mkdir();active=plan["active"];candidates=phase["candidates"];training=plan["training"]
    screens=[];accepted=[]
    for c in candidates:
        result=screen(active["base"],c);screens.append(dict(candidate_id=c["candidate_id"],**result))
        if result["passed"]:accepted.append(c)
    atomic_json(root/"linear-screen.json",dict(candidates=screens))
    print("SCREEN",method,"stable",len(accepted),"of",len(candidates),flush=True)
    assert accepted and accepted[0]["candidate_id"]==0
    records=stage(root/"development",active,training,accepted,"development")
    _,assessed=select(accepted,records,active["thresholds"],80)
    def group(cid,family):return [r for r in records if r["candidate_id"]==cid and r["family"]==family]
    def count(rs,metric=None):return sum(bool(r["issues"]) if metric is None else any(x["metric"]==metric for x in r["issues"]) for r in rs)
    def mean(rs):return sum(r["metrics"]["normalized_rmse"] for r in rs)/len(rs)
    good=[]
    for c in assessed[1:]:
        if c["score"][0]:continue
        cid=c["candidate_id"]
        gates=all(count(group(cid,f),m)<=count(group(0,f),m) for f in ("fresh_domain","boundary") for m in (None,"saturation_fraction","input_variation_rate"))
        if gates and mean(group(cid,"fresh_domain"))<=mean(group(0,"fresh_domain")):good.append(c)
    finalists=sorted(good,key=lambda x:(*x["score"],x["candidate_id"]))[:3]
    atomic_json(root/"development-decision.json",dict(candidates=assessed,short_eligible_ids=[x["candidate_id"] for x in good],finalist_ids=[x["candidate_id"] for x in finalists]))
    if not finalists:
        atomic_json(root/"decision.json",dict(approved=False,outcome="no_development_candidate",validation_started=False));print("NO_SHORT_CANDIDATE",method,flush=True);return
    cases=recovery_cases(active)
    recs=stage(root/"recovery-development",active,cases,[accepted[0]]+finalists,"recovery-development")
    values=recovery_summary(root/"recovery-development",cases,recs);atomic_json(root/"recovery-development-summary.json",dict(cases=values))
    eligible=[];basevalues=[x for x in values if x["candidate_id"]==0]
    for c in finalists:
        group_=[x for x in values if x["candidate_id"]==c["candidate_id"]]
        gates=all(x["completed"] and x["recovery_after_release_s"] is not None and x["final_10s_max_abs_error"]<=.01 for x in group_)
        gates=gates and all(max(x["recovery_after_release_s"] for x in group_ if (x["family"]=="initial_offset")==initial)<=max(x["recovery_after_release_s"] for x in basevalues if (x["family"]=="initial_offset")==initial)+1e-9 for initial in (True,False))
        gates=gates and next(x for x in screens if x["candidate_id"]==c["candidate_id"])["worst_decay_rate_per_s"]>=.07958738256713098-1e-9
        if gates:eligible.append(c)
    if not eligible:
        atomic_json(root/"decision.json",dict(approved=False,outcome="no_recovery_candidate",validation_started=False));print("NO_RECOVERY_CANDIDATE",method,flush=True);return
    best=min(eligible,key=lambda x:(*x["score"],x["candidate_id"]))
    selection=dict(candidate=best,baseline=accepted[0],eligible_ids=[x["candidate_id"] for x in eligible],master_plan_sha256=sha(OUT/"plan.json"),
        development_checksums_sha256=sha(root/"development/checksums.json"),recovery_checksums_sha256=sha(root/"recovery-development/checksums.json"),selected_before_validation=True)
    atomic_json(root/"selection.json",selection);h=sha(root/"selection.json")
    print("FROZEN",method,best["candidate_id"],best["score"],flush=True)
    roles=[dict(accepted[0],candidate_id=0),dict(best,candidate_id=1)]
    from controlstresslab.tuning_validation import reserve_observations
    reserve_observations(root,[x["input_sha256"] for x in phase["validation"]],h)
    fresh=stage(root/"validation",active,phase["validation"],roles,"validation",h)
    groups=comparison(fresh,0,1,active["thresholds"]);atomic_json(root/"validation-summary.json",dict(groups=groups,selection_sha256=h))
    recs=stage(root/"recovery-final",active,cases,roles,"recovery-final",h)
    recovery_values=recovery_summary(root/"recovery-final",cases,recs);atomic_json(root/"recovery-final-summary.json",dict(cases=recovery_values))
    scopes=scope_cases(active);recs=stage(root/"scope-final",active,scopes,roles,"scope-final",h)
    tails=recovery_summary(root/"scope-final",scopes,recs);atomic_json(root/"scope-final-summary.json",dict(cases=tails))
    verdict={}
    for metric in ("error_max","saturation_max","variation_max"):
        verdict[metric]=sum(g["improved"]["violations"][metric] for g in groups.values())<=sum(g["baseline"]["violations"][metric] for g in groups.values())
    verdict["domain_mean"]=groups["fresh_domain"]["improved"]["mean"]["normalized_rmse"]<=groups["fresh_domain"]["baseline"]["mean"]["normalized_rmse"]
    verdict["strict_error_improvement"]=sum(g["improved"]["violations"]["error_max"] for g in groups.values())<sum(g["baseline"]["violations"]["error_max"] for g in groups.values()) or groups["fresh_domain"]["improved"]["mean"]["normalized_rmse"]<groups["fresh_domain"]["baseline"]["mean"]["normalized_rmse"]
    verdict["scope_tail"]=all(x["completed"] and x["final_10s_max_abs_error"]<=.01 for x in tails)
    for initial in (True,False):
        verdict["initial_recovery" if initial else "pulse_recovery"]=max(x["recovery_after_release_s"] for x in recovery_values if x["candidate_id"]==1 and (x["family"]=="initial_offset")==initial)<=max(x["recovery_after_release_s"] for x in recovery_values if x["candidate_id"]==0 and (x["family"]=="initial_offset")==initial)+1e-9
    verdict["recovery_tail"]=all(x["completed"] and x["final_10s_max_abs_error"]<=.01 for x in recovery_values)
    atomic_json(root/"decision.json",dict(approved=False,performance_gates_passed=all(verdict.values()),checks=verdict,independent_audit_pending=True,selection_sha256=h))
    print("GATES",method,json.dumps(verdict),flush=True)

if __name__=="__main__":
    plan=build_plan()
    for phase in plan["phases"]:run_phase(plan,phase)
