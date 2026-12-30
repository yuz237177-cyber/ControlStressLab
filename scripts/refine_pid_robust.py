"""Residual diagnosis and bounded robust-constrained PID refinement."""
from copy import deepcopy
import csv
import itertools
import json
import math
from pathlib import Path
import random
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"src"),str(ROOT/"skills/control-stability-research/scripts")]
from pid_noise_audit import audit as noise_audit
from controlstresslab import analysis_artifacts as artifacts
from controlstresslab.experiment import atomic_json,read_trace,sha
from controlstresslab.frequency_model import compile_model
from controlstresslab.pid_robustness import sensitivity_peaks
from controlstresslab.refinement import training_cases,select,finish,validation_cases,validate,default_config
from controlstresslab.tuning import run_cases,source_snapshot
from controlstresslab.tuning_protocol import digest,input_payload
from controlstresslab.active_design import make_case
import refine_pid_long_recovery as long

OUTPUT=ROOT/"outputs/pid-robust-refinement-r1"
OLD=ROOT/"outputs/pid-papers-refinement-r2"
PROTOCOL=ROOT/"docs/PID_ROBUST_REFINEMENT_PROTOCOL.md"

def read(path):return json.loads(Path(path).read_text(encoding="utf8"))

def stage(name,active,cases,candidates,long_stats=False):
    output,manifest=artifacts.begin(OUTPUT/name,"refinement-observed-development-1.1",active,len(cases)*len(candidates))
    for path in ("inputs","runs"):(output/path).mkdir()
    atomic_json(output/"plan.json",dict(cases=cases,candidates=candidates,observed_inputs=True,protocol_sha256=sha(PROTOCOL)))
    source_snapshot(output);records=[]
    run_cases(output,active,cases,candidates,records,manifest,name,None,None)
    summary=dict(stage=name,scope="observed-input diagnosis/development")
    if long_stats:summary["cases"]=long.stats(output,records,cases)
    finish(output,manifest,records,summary,False)
    return records

def profile(base,parameters,limits=None,grid=257):
    rows=[]
    points=[(.5,15),(1.8,15),(.5,0),(1.8,0)]
    points += [(m,d) for m in (.5,.825,1.15,1.475,1.8) for d in range(16) if (m,d) not in points]
    for mass,delay in points:
        c=deepcopy(base);c["plant"]["mass_kg"]=mass;c["conditions"]["measurement_delay_s"]=delay*.02
        c["controllers"][1]["parameters"]=parameters
        model=compile_model(c,"PID_aw")
        try:
            peaks=sensitivity_peaks(model,grid)
            rate=-math.log(peaks["spectral_radius"])/.02
            noise=noise_audit(model,.005,5.)["predicted_normalized_noise_variation_per_s"]
            row=dict(mass_kg=mass,delay_s=delay*.02,decay_rate_per_s=rate,noise_variation_per_s=noise,
                     Ms=peaks["peaks"]["S"]["value"],Mt=peaks["peaks"]["T"]["value"],frequency=peaks)
        except ValueError as exc:
            return dict(passed=False,reason=str(exc),points=rows,checked=len(rows))
        rows.append(row)
        if limits and (rate<limits["decay_rate_per_s"]*(1-1e-9) or noise>limits["noise_variation_per_s"]*(1+1e-9) or row["Ms"]>limits["Ms"]*(1+1e-9) or row["Mt"]>limits["Mt"]*(1+1e-9)):
            return dict(passed=False,reason="finite-grid constraint",points=rows,checked=len(rows))
    return dict(passed=True,checked=len(rows),points=rows,worst=dict(decay_rate_per_s=min(x["decay_rate_per_s"] for x in rows),
                **{k:max(x[k] for x in rows) for k in ("Ms","Mt","noise_variation_per_s")}))

def diagnose():
    if OUTPUT.exists():raise FileExistsError("Preserve previous study")
    OUTPUT.mkdir()
    active=read(ROOT/"configs/active-second-order-pid-papers.json")
    records=[r for r in read(OLD/"validation/results.json") if r["candidate_id"]==1]
    rows=[]
    for r in records:
        trace=read_trace(OLD/"validation",r);d=r["run_config"]["disturbance"];start=d["start_s"];release=start+d["pulse_width_s"]
        sse=dict(before_pulse=0.,during_pulse=0.,after_pulse=0.)
        for x in trace:
            if x["time_s"]<.5-1e-12 or not x["interval_s"]:continue
            phase="before_pulse" if x["time_s"]<start else "during_pulse" if x["time_s"]<release else "after_pulse"
            sse[phase]+=(x["reference"]-x["output"])**2*x["interval_s"]
        rows.append(dict(case_id=r["case_id"],input_sha256=r["stimulus_sha256"],point=r["point"],family=r["family"],
            nrmse=r["metrics"]["normalized_rmse"],failed=bool(r["issues"]),sse=sse,largest_sse_window=max(sse,key=sse.get),
            static_pulse_required_input=2-d["amplitude"],static_pulse_equilibrium_within_limit=abs(2-d["amplitude"])<=5,
            trace_file=str(OLD/"validation"/r["trace_file"])))
    failed=[r for r in rows if r["failed"]]
    summary=dict(source_checksums_sha256=sha(OLD/"validation/checksums.json"),cases=rows,
        total=len(rows),failed=len(failed),failure_windows={k:sum(r["largest_sse_window"]==k for r in failed) for k in ("before_pulse","during_pulse","after_pulse")},
        failure_sse={k:sum(r["sse"][k] for r in failed) for k in ("before_pulse","during_pulse","after_pulse")},
        static_equilibrium_infeasible=sum(not r["static_pulse_equilibrium_within_limit"] for r in rows),
        scope="time-window accounting is descriptive, not causal error decomposition")
    atomic_json(OUTPUT/"residual-diagnosis.json",summary)
    params=active["base"]["controllers"][1]["parameters"]
    baseline=profile(active["base"],params,grid=1025)
    atomic_json(OUTPUT/"baseline-robustness.json",baseline)
    print("DIAGNOSIS",json.dumps({k:summary[k] for k in ("total","failed","failure_windows","failure_sse","static_equilibrium_infeasible")}),flush=True)
    print("BASELINE",json.dumps(baseline["worst"]),flush=True)

def run():
    if not PROTOCOL.exists():raise FileNotFoundError(PROTOCOL)
    if (OUTPUT/"preflight-plan.json").exists():raise FileExistsError("Preserve observed study")
    active=read(ROOT/"configs/active-second-order-pid-papers.json");base=active["base"];original=base["controllers"][1]["parameters"]
    oldrecords=[r for r in read(OLD/"validation/results.json") if r["candidate_id"]==1]
    normalized=[dict(**r,unit_point=[(r["point"][a["key"]]-a["low"])/(a["high"]-a["low"]) for a in active["axes"]]) for r in oldrecords]
    training=training_cases(dict(records=normalized,manifest=dict(config=active)),32)
    observed=set(read(OLD/"search/plan.json")["observed_input_sha256"])
    for directory in ("pid-papers-refinement-r1","pid-papers-refinement-r2"):
        for r in read(ROOT/"outputs"/directory/"validation/results.json"):observed.add(r["stimulus_sha256"])
    config=default_config();config.update(training_cases=32,global_candidates=25,local_candidates=0,parameter_seed=101041,
        validation_seeds=[102101,102102,102103,102104],boundary_seed=103991,max_runs=2000,max_intervals=2_000_000)
    fresh=validation_cases(config,active,observed)
    plan=dict(config=config,active=active,training=training,validation=fresh,observed_input_sha256=sorted(observed),
        source_manifest_sha256=sha(OLD/"validation/manifest.json"),protocol_sha256=sha(PROTOCOL),
        baseline_profile_sha256=sha(OUTPUT/"baseline-robustness.json"),
        budget=dict(max_runs=1272,max_intervals=1238400,validation_runs=320))
    atomic_json(OUTPUT/"preflight-plan.json",plan)
    # All diagnoses are observed-input development. Original input/noise is paired.
    ordered=sorted(oldrecords,key=lambda x:x["metrics"]["normalized_rmse"],reverse=True)
    diagnostic=ordered[:8]+sorted([r for r in oldrecords if r["issues"]],key=lambda x:x["metrics"]["normalized_rmse"])[:4]+sorted([r for r in oldrecords if not r["issues"]],key=lambda x:x["metrics"]["normalized_rmse"],reverse=True)[:4]
    assert len({r["stimulus_sha256"] for r in diagnostic})==16
    cases=[]
    for r in diagnostic:
        for tag in ("original","noise_off","pulse_off","both_off"):
            v=deepcopy(r["run_config"])
            if tag in ("noise_off","both_off"):v["conditions"]["noise_std"]=0.
            if tag in ("pulse_off","both_off"):v["disturbance"]["amplitude"]=0.
            cases.append(dict(case_id=f"diagnosis_{len(cases):03d}",family=tag,condition_index=len(cases),input_index=0,
                point=r["point"],seed=r["seed"],run_config=v,input_sha256=digest(input_payload(v)),contract_sha256=r["contract_sha256"],original_case_id=r["case_id"]))
    stage("counterfactuals",active,cases,[dict(candidate_id=0,parameters=original)])
    baseline=read(OUTPUT/"baseline-robustness.json")["worst"]
    limits=dict(baseline,Ms=.9*baseline["Ms"],Mt=.9*baseline["Mt"])
    rng=random.Random(101041);logs=[];feedbacks=[]
    for i in range(128):
        p=deepcopy(original)
        for key in ("kp","ki","kd","derivative_filter_s"):p[key]*=math.exp(rng.uniform(-.4,.4))
        result=profile(base,p,limits,grid=257)
        entry=dict(proposal_id=i,parameters=p,**result);logs.append(entry)
        if result["passed"]:feedbacks.append(entry)
        if i%16==15:print("PROFILE",i+1,"eligible",len(feedbacks),flush=True)
    # Select by normalized robust envelopes, independent of short time simulations.
    feedbacks.sort(key=lambda x:(x["worst"]["Ms"]/baseline["Ms"]+x["worst"]["Mt"]/baseline["Mt"],-x["worst"]["decay_rate_per_s"],x["proposal_id"]))
    chosen=feedbacks[:4]
    atomic_json(OUTPUT/"robustness-screen.json",dict(baseline=baseline,limits=limits,proposals=logs,selected_feedback_ids=[x["proposal_id"] for x in chosen],
        matrix_points_checked=sum(x["checked"] for x in logs),scope="finite 5-mass x 16 fixed-delay grid, numerical frequency peaks, unsaturated noise proxy"))
    proposed=[dict(candidate_id=0,parameters=deepcopy(original),baseline=True)]
    for feedback in chosen:
        for beta,c in itertools.product((.8,1.),(.25,.5,.75)):
            p=dict(feedback["parameters"],beta=beta,derivative_reference_weight=c)
            proposed.append(dict(candidate_id=len(proposed),parameters=p,baseline=False,proposal_id=feedback["proposal_id"]))
    plan["budget"].update(search_runs=32*len(proposed),actual_reserved_runs=64+32*len(proposed)+12*(1+min(3,len(proposed)-1))+320+24+16)
    plan["robustness_screen_sha256"]=sha(OUTPUT/"robustness-screen.json")
    folder,manifest=artifacts.begin(OUTPUT/"search","refinement-search-1.1",config,32*len(proposed));records=[]
    for name in ("inputs","runs"):(folder/name).mkdir()
    for name,value in (("config",config),("plan",plan),("candidates",proposed)):
        atomic_json(folder/f"{name}.json",value)
    source_snapshot(folder)
    run_cases(folder,active,training,proposed,records,manifest,"search",None,None)
    _,assessed=select(proposed,records,active["thresholds"],32)
    def violations(cid,metric):return sum(any(x["metric"]==metric for x in r["issues"]) for r in records if r["candidate_id"]==cid)
    short_good=[x for x in assessed[1:] if x["score"][0]==0 and x["score"][1]<=assessed[0]["score"][1] and all(violations(x["candidate_id"],m)<=violations(0,m) for m in ("saturation_fraction","input_variation_rate"))]
    finalists=sorted(short_good,key=lambda x:(*x["score"],x["candidate_id"]))[:3]
    recovery=long.first.pd.engine.r4.recovery_cases(active)
    stage("recovery-development",active,recovery,[proposed[0]]+finalists,long_stats=True)
    values=read(OUTPUT/"recovery-development/summary.json")["cases"]
    old=[x for x in values if x["candidate_id"]==0]
    eligible=[]
    for candidate in finalists:
        group=[x for x in values if x["candidate_id"]==candidate["candidate_id"]]
        tail=all(x["completed"] and x["final_10s_max_abs_error"]<=.01 and x["recovery_after_release_s"] is not None for x in group)
        gates=tail and all(max(x["recovery_after_release_s"] for x in group if (x["family"]=="initial_offset")==initial)<=max(x["recovery_after_release_s"] for x in old if (x["family"]=="initial_offset")==initial)+1e-9 for initial in (True,False))
        refined=profile(base,candidate["parameters"],limits,grid=2049)
        atomic_json(OUTPUT/f"finalist-{candidate['candidate_id']}-profile.json",refined)
        if gates and refined["passed"]:eligible.append(candidate)
    if not eligible:
        finish(folder,manifest,records,dict(stage="development",outcome="no_feasible_candidate",selected=None,candidates=assessed,budget=plan["budget"],validation_started=False),True)
        atomic_json(OUTPUT/"decision.json",dict(approved=False,reason="no finalist passes short, long recovery and refined robustness gates",finalists=[x["candidate_id"] for x in finalists]))
        print("NO_FEASIBLE_CANDIDATE",flush=True);return
    best=min(eligible,key=lambda x:(*x["score"],x["candidate_id"]))
    selection=dict(schema="refinement-selection-1.1",candidate=best,baseline=proposed[0],active=active,validation=fresh,
        plan_sha256=sha(folder/"plan.json"),source_manifest_sha256=plan["source_manifest_sha256"],thresholds=active["thresholds"],eligible_candidate_ids=[x["candidate_id"] for x in eligible],
        rule="finite-grid no-worse decay/noise/S/T envelopes, no-worse short counts, no-worse worst initial and pulse recovery, lexicographic development score")
    atomic_json(folder/"selection.json",selection)
    improved=deepcopy(active);improved["base"]["controllers"][1]["parameters"]=best["parameters"]
    atomic_json(folder/"improved-active-config.json",improved)
    finish(folder,manifest,records,dict(stage="development",selected=best,candidates=assessed,budget=plan["budget"],selected_before_validation=True,selection_sha256=sha(folder/"selection.json")),True)
    print("FROZEN",json.dumps(best),flush=True)
    validate(OUTPUT/"validation",folder,plots=True)
    regressions()
    print("VALIDATION_COMPLETE",flush=True)

def regressions():
    selection=read(OUTPUT/"search/selection.json");active=selection["active"]
    candidates=[dict(candidate_id=0,parameters=selection["baseline"]["parameters"]),dict(candidate_id=1,parameters=selection["candidate"]["parameters"])]
    recovery=long.first.pd.engine.r4.recovery_cases(active)
    stage("recovery-final",active,recovery,candidates,long_stats=True)
    cases=[]
    for delay in (0.,.3):
        for kind in ("constant_load_positive","constant_load_negative","stiffness_under","stiffness_over"):
            c=deepcopy(active);b=c["base"];b["conditions"].update(duration_s=120.,noise_std=0.)
            b["disturbance"].update(kind="step",amplitude=(1. if kind.endswith("positive") else -1.) if kind.startswith("constant") else 0.,start_s=2.)
            b["plant"]["stiffness_N_m"]=3.2 if kind=="stiffness_under" else 4.8 if kind=="stiffness_over" else 4.
            case=make_case(c,{"conditions.measurement_delay_s":delay},74991,f"scope_{len(cases):03d}")
            case.update(family=kind,condition_index=len(cases));cases.append(case)
    records=stage("scope-final",active,cases,candidates)
    values=[]
    for r in records:
        tail=max(abs(x["reference"]-x["output"]) for x in read_trace(OUTPUT/"scope-final",r) if x["time_s"]>=110.)
        values.append(dict(case_id=r["case_id"],candidate_id=r["candidate_id"],final_10s_max_abs_error=tail))
    atomic_json(OUTPUT/"scope-summary.json",dict(cases=values))

if __name__=="__main__":
    if sys.argv[1:]==["diagnose"]:diagnose()
    elif sys.argv[1:]==["run"]:run()
    elif sys.argv[1:]==["regressions"]:regressions()
    else:raise SystemExit("choose diagnose, run or regressions")
