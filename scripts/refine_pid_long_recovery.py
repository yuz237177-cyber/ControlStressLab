"""PID paper round 2: gate initial and saturated recovery before parameter freeze."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import refine_pid_from_papers as first
from controlstresslab import analysis_artifacts as artifacts
from controlstresslab.experiment import atomic_json,read_trace,sha
from controlstresslab.refinement import default_config,prepare,select,finish,validate
from controlstresslab.tuning import run_cases,source_snapshot

ROOT=first.ROOT
OUTPUT=ROOT/"outputs/pid-papers-refinement-r2"


def stats(folder,records,cases):
    result=[]
    for r in records:
        case=next(c for c in cases if r["case_id"]==f"c{r['candidate_id']}_{c['case_id']}")
        release=case["release_s"];rows=read_trace(folder,r);end=r["scenario"]["duration_s"];dt=r["scenario"]["dt_s"]
        outside=[x["time_s"] for x in rows if x["time_s"]>=release and abs(x["reference"]-x["output"])>.01]
        last=max(outside,default=None)
        entry=max(release,last+dt) if last is not None and last<end-dt else release if last is None else None
        sat=[x["time_s"] for x in rows if x["applied_input"] is not None and abs(x["requested_input"]-x["applied_input"])>1e-10]
        tail=[abs(x["reference"]-x["output"]) for x in rows if x["time_s"]>=end-10]
        result.append(dict(case_id=r["case_id"],candidate_id=r["candidate_id"],completed=r["metrics"]["status"]=="completed",
            family=r["family"],point=r["point"],observed_saturation=bool(sat),last_saturated_action_s=max(sat,default=None),
            sustained_band_entry_s=entry,recovery_after_release_s=None if entry is None else entry-release,
            final_10s_max_abs_error=max(tail,default=None),trace_file=r["trace_file"]))
    return result


def long_stage(folder,active,cases,proposed,stage):
    output,manifest=artifacts.begin(folder,"refinement-long-development-1.1",active,len(cases)*len(proposed));records=[]
    try:
        for name in ("inputs","runs"):(output/name).mkdir()
        atomic_json(output/"plan.json",dict(cases=cases,candidates=proposed,previously_observed_inputs=True,
                    protocol_sha256=sha(ROOT/"docs/PID_PAPERS_LONG_RECOVERY_PROTOCOL.md")))
        source_snapshot(output)
        run_cases(output,active,cases,proposed,records,manifest,stage,None,None)
        values=stats(output,records,cases)
        finish(output,manifest,records,dict(stage=stage,cases=values,scope="observed-input development regression; not held-out validation"),False)
        return values
    except BaseException as exc:
        artifacts.interrupted(output,manifest,records,0,exc);raise


def search():
    if OUTPUT.exists():raise FileExistsError("保留第二轮数据")
    OUTPUT.mkdir()
    old=ROOT/"outputs/pid-papers-refinement-r1"
    active=first.read(old/"search/selection.json")["active"]
    screen=first.read(old/"feedback-noise-screen.json")
    original=active["base"]["controllers"][1]["parameters"]
    protocol_sha=sha(ROOT/"docs/PID_PAPERS_LONG_RECOVERY_PROTOCOL.md")
    atomic_json(OUTPUT/"preflight-plan.json",dict(protocol_sha256=protocol_sha,max_runs=1156,max_intervals=1924800,
        initial_source_ids=screen["selected_feedback_ids"],fresh_seeds=[92101,92102,92103,92104],boundary_seed=93991))
    feedbacks=[x for source_id in screen["selected_feedback_ids"] for x in screen["candidates"] if x["source_candidate_id"]==source_id]
    recovery=first.pd.engine.r4.recovery_cases(active)
    initial=[x for x in recovery if x["family"]=="initial_offset"]
    pulses=[x for x in recovery if x["family"]!="initial_offset"]
    proposed_initial=[dict(candidate_id=0,parameters=original)]+[dict(candidate_id=i+1,parameters=x["parameters"]) for i,x in enumerate(feedbacks)]
    initial_values=long_stage(OUTPUT/"initial-screen",active,initial,proposed_initial,"initial_development")
    baseline_worst=max(x["recovery_after_release_s"] for x in initial_values if x["candidate_id"]==0)
    prior=first.read(old/"search/summary.json")["candidates"]
    allowed=[]
    for i,feedback in enumerate(feedbacks,1):
        group=[x for x in initial_values if x["candidate_id"]==i]
        passed=all(x["completed"] and not x["observed_saturation"] and x["final_10s_max_abs_error"]<=.01 and x["recovery_after_release_s"] is not None for x in group) and max(x["recovery_after_release_s"] or 0. for x in group)<=baseline_worst
        if passed:
            score=min(x["score"] for x in prior[1:] if x["source_feedback_id"]==feedback["source_candidate_id"])
            allowed.append(dict(**feedback,initial_screen_id=i,prior_best_score=score))
    chosen=sorted(allowed,key=lambda x:(*x["prior_best_score"],x["source_candidate_id"]))[:2]
    atomic_json(OUTPUT/"initial-decision.json",dict(baseline_worst_s=baseline_worst,eligible_ids=[x["source_candidate_id"] for x in allowed],
                chosen_ids=[x["source_candidate_id"] for x in chosen],score_source_sha256=sha(old/"search/summary.json")))
    if not chosen:
        print("NO_FEASIBLE_INITIAL_RECOVERY",flush=True);return False
    proposed=[dict(candidate_id=0,parameters=deepcopy(original),baseline=True)]
    for feedback in chosen:
        for weight in (0.,.25,.5):
            for tracking in (0.,.3,1.):
                proposed.append(dict(candidate_id=len(proposed),parameters=dict(**feedback["parameters"],beta=1.,derivative_reference_weight=weight,anti_windup_tracking_s=tracking),
                    baseline=False,source_feedback_id=feedback["source_candidate_id"],initial_screen_id=feedback["initial_screen_id"]))
    c=default_config();c.update(global_candidates=len(proposed),local_candidates=0,training_cases=32,max_runs=1156,
        validation_seeds=[92101,92102,92103,92104],boundary_seed=93991,parameter_seed=91041,
        ranges=dict(kp=[.8,2.2],ki=[.25,1.],kd=[1.2,2.4],derivative_filter_s=[.06,.16]))
    plan=prepare(ROOT/"outputs/v1.1-pilot-2026-11-01/second-order",c)
    old_plan=first.read(old/"search/plan.json")
    plan["active"]=active;plan["training"]=old_plan["training"];plan["recovery"]=recovery
    observed=set(old_plan["observed_input_sha256"])|{r["stimulus_sha256"] for r in first.read(old/"validation/results.json")}
    assert observed.isdisjoint(x["input_sha256"] for x in plan["validation"])
    plan["observed_input_sha256"]=sorted(observed)
    plan["paper_protocol_sha256"]=protocol_sha
    plan["initial_decision_sha256"]=sha(OUTPUT/"initial-decision.json")
    plan["budget"].update(initial_development_runs=36,pulse_development_runs=8*len(proposed),recovery_runs=24,diagnostics_runs=16,
        including_all_runs=36+len(proposed)*40+320+24+16,
        including_all_intervals=36*6000+len(proposed)*32*600+8*len(proposed)*6000+320*600+24*6000+16*6000)
    assert plan["budget"]["including_all_intervals"]<=1924800
    plan["regression_input_policy"]="initial and saturated recovery are observed-input development; final regression inputs also observed; only new seed domain/boundary is held out"
    folder,manifest=artifacts.begin(OUTPUT/"search","refinement-search-1.1",c,len(proposed)*32);records=[]
    try:
        for name in ("inputs","runs"):(folder/name).mkdir()
        for name,value in (("config",c),("plan",plan),("candidates",proposed),("stability-screen",screen)):
            atomic_json(folder/f"{name}.json",value)
        source_snapshot(folder)
        run_cases(folder,active,plan["training"],proposed,records,manifest,"search",None,None)
        _,assessed=select(proposed,records,active["thresholds"],32)
        pulse_values=long_stage(OUTPUT/"pulse-development",active,pulses,proposed,"saturation_development")
        baseline_pulse=max(x["recovery_after_release_s"] for x in pulse_values if x["candidate_id"]==0)
        def violations(cid,metric):return sum(any(x["metric"]==metric for x in r["issues"]) for r in records if r["candidate_id"]==cid)
        eligible=[]
        for candidate in assessed[1:]:
            cid=candidate["candidate_id"]
            group=[x for x in pulse_values if x["candidate_id"]==cid]
            recovery_ok=all(x["completed"] and x["recovery_after_release_s"] is not None and x["final_10s_max_abs_error"]<=.01 for x in group) and max(x["recovery_after_release_s"] or 0. for x in group)<=baseline_pulse
            if recovery_ok and candidate["score"][0]==0 and candidate["score"][1]<=assessed[0]["score"][1] and all(violations(cid,m)<=violations(0,m) for m in ("saturation_fraction","input_variation_rate")):
                eligible.append(candidate)
        if not eligible:
            manifest.update(execution_complete=True,requirements_met=False,outcome="no_feasible_candidate")
            finish(folder,manifest,records,dict(stage="development",outcome="no_feasible_candidate",selected=None,candidates=assessed,budget=plan["budget"],validation_started=False),False)
            print("NO_FEASIBLE_CANDIDATE",flush=True);return False
        best=min(eligible,key=lambda x:(*x["score"],x["candidate_id"]))
        selection=dict(schema="refinement-selection-1.1",candidate=best,baseline=proposed[0],active=active,validation=plan["validation"],
            plan_sha256=sha(folder/"plan.json"),source_manifest_sha256=plan["source_manifest_sha256"],thresholds=active["thresholds"],
            eligible_candidate_ids=[x["candidate_id"] for x in eligible],stability_screen_sha256=sha(folder/"stability-screen.json"),
            initial_decision_sha256=sha(OUTPUT/"initial-decision.json"),pulse_development_sha256=sha(OUTPUT/"pulse-development/checksums.json"),
            rule="positive-integral 2DOF PID; 2x finite decay/full noise gate reused; initial/saturation long development gates; no worse short violation counts; original lexicographic score")
        atomic_json(folder/"selection.json",selection)
        improved=deepcopy(active);improved["base"]["controllers"][1]["parameters"]=best["parameters"]
        improved["base"]["name"]="二阶抗扰 · 双自由度PID与长时恢复验收"
        atomic_json(folder/"improved-active-config.json",improved)
        finish(folder,manifest,records,dict(stage="development",selected=best,candidates=assessed,budget=plan["budget"],selected_before_validation=True,selection_sha256=sha(folder/"selection.json")),False)
        print("FROZEN",json.dumps(best),flush=True);return True
    except BaseException as exc:
        artifacts.interrupted(folder,manifest,records,0,exc);raise


if __name__=="__main__":
    if search():
        print(validate(OUTPUT/"validation",OUTPUT/"search",plots=True),flush=True)
        first.pd.engine.r4.OUTPUT=OUTPUT;first.pd.engine.r4.recovery()
        first.pd.OUTPUT=OUTPUT;first.pd.diagnostics()
