"""Literature-guided 2DOF reference shaping, tracking anti-windup and noise screening."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
sys.path.insert(0,str(ROOT/"skills/control-stability-research/scripts"))
from pid_noise_audit import audit as noise_audit
from controlstresslab import analysis_artifacts as artifacts
from controlstresslab.active_design import distance
from controlstresslab.experiment import atomic_json,sha
from controlstresslab.frequency_model import compile_model
from controlstresslab.refinement import default_config,prepare,training_cases,select,finish,validate
from controlstresslab.stability import decay_summary
from controlstresslab.tuning import run_cases,source_snapshot
import refine_second_order_pd as pd

OUTPUT=ROOT/"outputs/pid-papers-refinement-r1"


def read(path):return json.loads(path.read_text(encoding="utf8"))


def extra_cases(active,records):
    before={r["stimulus_sha256"]:r for r in records if r["candidate_id"]==0}
    after={r["stimulus_sha256"]:r for r in records if r["candidate_id"]==1}
    selected=[r for h,r in before.items() if not r["issues"] and after[h]["issues"]]
    assert len(selected)==3
    normalized=[dict(**r,unit_point=[(r["point"][a["key"]]-a["low"])/(a["high"]-a["low"]) for a in active["axes"]]) for r in before.values()]
    order=training_cases(dict(records=normalized,manifest=dict(config=active)),16)
    selected_hashes={r["stimulus_sha256"] for r in selected}
    chosen=[dict(case_id=f"pd_observed_{i:03d}",family="counterexample",condition_index=24+i,input_index=0,point=r["point"],seed=r["seed"],
                 run_config=r["run_config"],input_sha256=r["stimulus_sha256"],contract_sha256=r["contract_sha256"],original_case_id=r["case_id"]) for i,r in enumerate(selected)]
    for case in order:
        if case["input_sha256"] in selected_hashes:continue
        selected_hashes.add(case["input_sha256"])
        case.update(case_id=f"pd_observed_{len(chosen):03d}",condition_index=24+len(chosen))
        chosen.append(case)
        if len(chosen)==8:break
    assert len(chosen)==8
    return chosen


def noise_screen(base,params):
    points=[]
    for mass in (.5,.825,1.15,1.475,1.8):
        for delay in range(16):
            c=deepcopy(base);c["plant"]["mass_kg"]=mass;c["conditions"]["measurement_delay_s"]=delay*.02
            c["controllers"][1]["parameters"]=params
            model=compile_model(c,"PID_aw")
            pole=decay_summary(model["closed"]["A"],.02)
            audit=noise_audit(model,.005,5.)
            points.append({**pole,**audit,"mass_kg":mass,"delay_s":delay*.02})
    return dict(points=points,worst_decay_rate_per_s=min(p["decay_rate_per_s"] for p in points),
                worst_noise_variation_per_s=max(p["predicted_normalized_noise_variation_per_s"] for p in points))


def search():
    if OUTPUT.exists() and any(p.name!="preflight-plan.json" for p in OUTPUT.iterdir()):raise FileExistsError("不覆盖文献改进结果")
    OUTPUT.mkdir(exist_ok=True)
    c=default_config();c.update(global_candidates=73,local_candidates=0,training_cases=32,
        parameter_seed=81041,validation_seeds=[82101,82102,82103,82104],boundary_seed=83991,max_runs=2696,
        ranges=dict(kp=[.8,2.2],ki=[.25,1.],kd=[1.2,2.4],derivative_filter_s=[.06,.16]))
    plan=prepare(ROOT/"outputs/v1.1-pilot-2026-11-01/second-order",c)
    active=read(ROOT/"configs/active-second-order-improved.json")
    previous=read(ROOT/"outputs/second-order-refinement-r5/search/plan.json")
    pd_records=read(ROOT/"outputs/second-order-pd-comparison/validation/results.json")
    plan["active"]=active
    plan["training"]=previous["training"][:24]+extra_cases(active,pd_records)
    assert len({x["input_sha256"] for x in plan["training"]})==32
    observed=set(previous["observed_input_sha256"])|{r["stimulus_sha256"] for r in pd_records}
    assert observed.isdisjoint(x["input_sha256"] for x in plan["validation"])
    plan["observed_input_sha256"]=sorted(observed)
    plan["recovery"]=pd.engine.r4.recovery_cases(active)
    plan["budget"].update(recovery_runs=24,diagnostics_runs=16,including_all_runs=2696,including_all_intervals=1833600)
    plan["paper_protocol_sha256"]=sha(ROOT/"docs/PID_PAPERS_REFINEMENT_PROTOCOL.md")
    plan["regression_input_policy"]="120s recovery and scope diagnostics repeat previously observed inputs; not fresh validation"
    if (OUTPUT/"preflight-plan.json").exists():
        if read(OUTPUT/"preflight-plan.json")!=plan:raise ValueError("已有计划不匹配，拒绝覆盖")
    else:atomic_json(OUTPUT/"preflight-plan.json",plan)
    base=active["base"];original=base["controllers"][1]["parameters"]
    started=time.perf_counter();baseline=noise_screen(base,original)
    old=read(ROOT/"outputs/second-order-refinement-r5/search/summary.json")["candidates"]
    logs=[dict(source_candidate_id=0,parameters=original,**baseline)]
    eligible=[]
    for candidate in old[1:]:
        p=candidate["parameters"]
        if p["ki"]<.3:continue
        report=noise_screen(base,p)
        passed=report["worst_decay_rate_per_s"]>=2*baseline["worst_decay_rate_per_s"] and report["worst_noise_variation_per_s"]<=baseline["worst_noise_variation_per_s"]
        entry=dict(source_candidate_id=candidate["candidate_id"],parameters=p,prior_score=candidate["score"],passed=passed,**report)
        logs.append(entry)
        if passed:eligible.append(entry)
    chosen=sorted(eligible,key=lambda x:(*x["prior_score"],x["source_candidate_id"]))[:8]
    screen=dict(candidates=logs,selected_feedback_ids=[x["source_candidate_id"] for x in chosen],baseline=baseline,
        matrix_covariance_evaluations=sum(len(x["points"]) for x in logs),wall_s=time.perf_counter()-started,
        skill_source_sha256=sha(ROOT/"skills/control-stability-research/scripts/pid_noise_audit.py"),
        scope="finite fixed-delay unsaturated internal poles and stationary discrete white-noise proxy; new reference weights and tracking leave original feedback unchanged")
    atomic_json(OUTPUT/"feedback-noise-screen.json",screen)
    if len(chosen)!=8:raise RuntimeError("不足8个满足衰减与完整噪声筛选的反馈，不放宽门槛")
    proposed=[dict(candidate_id=0,parameters=deepcopy(original),baseline=True)]
    for feedback in chosen:
        for weight in (0.,.25,.5):
            for tracking in (0.,.3,1.):
                params=dict(**feedback["parameters"],beta=1.,derivative_reference_weight=weight,anti_windup_tracking_s=tracking)
                proposed.append(dict(candidate_id=len(proposed),parameters=params,baseline=False,source_feedback_id=feedback["source_candidate_id"]))
    folder,manifest=artifacts.begin(OUTPUT/"search","refinement-search-1.1",c,2336);records=[]
    try:
        for name in ("inputs","runs"):(folder/name).mkdir()
        for name,value in (("config",c),("plan",plan),("candidates",proposed),("stability-screen",screen)):
            atomic_json(folder/f"{name}.json",value)
        source_snapshot(folder)
        run_cases(folder,active,plan["training"],proposed,records,manifest,"search",None,None)
        _,assessed=select(proposed,records,active["thresholds"],32)
        def violations(cid,metric):return sum(any(x["metric"]==metric for x in r["issues"]) for r in records if r["candidate_id"]==cid)
        good=[x for x in assessed[1:] if x["score"][0]==0 and x["score"][1]<=assessed[0]["score"][1] and all(violations(x["candidate_id"],m)<=violations(0,m) for m in ("saturation_fraction","input_variation_rate"))]
        if not good:
            manifest.update(execution_complete=True,requirements_met=False,outcome="no_feasible_candidate")
            atomic_json(folder/"no-selection.json",dict(reason="no candidate passes declared development gates",candidates=assessed))
            finish(folder,manifest,records,dict(stage="development",outcome="no_feasible_candidate",selected=None,candidates=assessed,budget=plan["budget"],validation_started=False),False)
            print("NO_FEASIBLE_CANDIDATE",flush=True)
            return False
        best=min(good,key=lambda x:(*x["score"],x["candidate_id"]))
        selection=dict(schema="refinement-selection-1.1",candidate=best,baseline=proposed[0],active=active,validation=plan["validation"],
            plan_sha256=sha(folder/"plan.json"),source_manifest_sha256=plan["source_manifest_sha256"],thresholds=active["thresholds"],
            eligible_candidate_ids=[x["candidate_id"] for x in good],stability_screen_sha256=sha(folder/"stability-screen.json"),
            rule="literature 2DOF/tracking; positive integral; 2x finite decay and complete stationary noise gate; development no-regression counts; original lexicographic performance score")
        atomic_json(folder/"selection.json",selection)
        improved=deepcopy(active);improved["base"]["controllers"][1]["parameters"]=best["parameters"]
        improved["base"]["name"]="二阶抗扰 · 文献双自由度PID与抗饱和"
        atomic_json(folder/"improved-active-config.json",improved)
        finish(folder,manifest,records,dict(stage="development",selected=best,candidates=assessed,budget=plan["budget"],selected_before_validation=True,selection_sha256=sha(folder/"selection.json")),False)
        print("FROZEN",json.dumps(best),flush=True)
        return True
    except BaseException as exc:
        artifacts.interrupted(folder,manifest,records,0,exc);raise


if __name__=="__main__":
    if search():
        print(validate(OUTPUT/"validation",OUTPUT/"search",plots=True),flush=True)
        pd.engine.r4.OUTPUT=OUTPUT;pd.engine.r4.recovery()
        pd.OUTPUT=OUTPUT;pd.diagnostics()
