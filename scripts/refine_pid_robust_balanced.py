"""Reuse fixed robust feedback proposals with representative observed development."""
from copy import deepcopy
import json
import random
import refine_pid_robust as first
from controlstresslab import analysis_artifacts as artifacts
from controlstresslab.experiment import atomic_json,sha
from controlstresslab.refinement import default_config,validation_cases,select,finish,validate
from controlstresslab.tuning import source_snapshot,run_cases

ROOT=first.ROOT
OUTPUT=ROOT/"outputs/pid-robust-refinement-r2"
PROTOCOL=ROOT/"docs/PID_ROBUST_BALANCED_PROTOCOL.md"

def main():
    if OUTPUT.exists():raise FileExistsError("Preserve observed study")
    OUTPUT.mkdir();first.OUTPUT=OUTPUT;first.PROTOCOL=PROTOCOL
    active=first.read(ROOT/"configs/active-second-order-pid-papers.json");original=active["base"]["controllers"][1]["parameters"]
    screen=first.read(ROOT/"outputs/pid-robust-refinement-r1/robustness-screen.json")
    chosen=[x for x in screen["proposals"] if x["passed"]]
    assert len(chosen)==27
    proposed=[dict(candidate_id=0,parameters=original,baseline=True)]
    proposed += [dict(candidate_id=i+1,parameters=dict(x["parameters"],beta=1.,derivative_reference_weight=.5),proposal_id=x["proposal_id"],baseline=False) for i,x in enumerate(chosen)]
    previous=[x for x in first.read(first.OLD/"validation/results.json") if x["candidate_id"]==1]
    rng=random.Random(111041);sample=[]
    for family,count in (("fresh_domain",64),("boundary",16)):
        pool=sorted([r for r in previous if r["family"]==family],key=lambda x:x["stimulus_sha256"])
        sample+=rng.sample(pool,count)
    training=[dict(case_id=f"train_{i:03d}",family=r["family"],condition_index=i,input_index=0,point=r["point"],seed=r["seed"],
                run_config=r["run_config"],input_sha256=r["stimulus_sha256"],contract_sha256=r["contract_sha256"]) for i,r in enumerate(sample)]
    observed=set(first.read(ROOT/"outputs/pid-robust-refinement-r1/search/plan.json")["observed_input_sha256"])
    observed.update(r["stimulus_sha256"] for r in first.read(ROOT/"outputs/pid-robust-refinement-r1/validation/results.json"))
    c=default_config();c.update(training_cases=80,global_candidates=28,local_candidates=0,validation_seeds=[112101,112102,112103,112104],boundary_seed=113991)
    fresh=validation_cases(c,active,observed)
    plan=dict(config=c,active=active,training=training,validation=fresh,observed_input_sha256=sorted(observed),
              source_manifest_sha256=sha(first.OLD/"validation/manifest.json"),protocol_sha256=sha(PROTOCOL),
              reused_robustness_screen_sha256=sha(ROOT/"outputs/pid-robust-refinement-r1/robustness-screen.json"),
              budget=dict(search_runs=2240,validation_runs=320,max_runs=2684,max_intervals=2280000))
    atomic_json(OUTPUT/"preflight-plan.json",plan)
    folder,manifest=artifacts.begin(OUTPUT/"search","refinement-search-1.1",c,2240);records=[]
    for name in ("inputs","runs"):(folder/name).mkdir()
    for name,value in (("config",c),("plan",plan),("candidates",proposed)):atomic_json(folder/f"{name}.json",value)
    source_snapshot(folder)
    run_cases(folder,active,training,proposed,records,manifest,"search",None,None)
    _,assessed=select(proposed,records,active["thresholds"],80)
    def group(cid,family):return [r for r in records if r["candidate_id"]==cid and r["family"]==family]
    def count(rs,metric=None):return sum(bool(r["issues"]) if metric is None else any(x["metric"]==metric for x in r["issues"]) for r in rs)
    def mean(rs):return sum(r["metrics"]["normalized_rmse"] for r in rs)/len(rs)
    eligible=[]
    for candidate in assessed[1:]:
        cid=candidate["candidate_id"]
        if candidate["score"][0]!=0:continue
        passed=all(count(group(cid,f),m)<=count(group(0,f),m) for f in ("fresh_domain","boundary") for m in (None,"saturation_fraction","input_variation_rate"))
        passed=passed and mean(group(cid,"fresh_domain"))<=mean(group(0,"fresh_domain"))
        if passed:eligible.append(candidate)
    finalists=sorted(eligible,key=lambda x:(*x["score"],x["candidate_id"]))[:6]
    atomic_json(OUTPUT/"short-decision.json",dict(eligible_ids=[x["candidate_id"] for x in eligible],finalist_ids=[x["candidate_id"] for x in finalists]))
    recovery=first.long.first.pd.engine.r4.recovery_cases(active)
    first.stage("recovery-development",active,recovery,[proposed[0]]+finalists,long_stats=True)
    values=first.read(OUTPUT/"recovery-development/summary.json")["cases"]
    allowed=[]
    for candidate in finalists:
        group_=[x for x in values if x["candidate_id"]==candidate["candidate_id"]];old=[x for x in values if x["candidate_id"]==0]
        good=all(x["completed"] and x["final_10s_max_abs_error"]<=.01 and x["recovery_after_release_s"] is not None for x in group_)
        good=good and all(max(x["recovery_after_release_s"] for x in group_ if (x["family"]=="initial_offset")==initial)<=max(x["recovery_after_release_s"] for x in old if (x["family"]=="initial_offset")==initial)+1e-9 for initial in (True,False))
        result=first.profile(active["base"],candidate["parameters"],screen["limits"],grid=2049)
        atomic_json(OUTPUT/f"finalist-{candidate['candidate_id']}-profile.json",result)
        if good and result["passed"]:allowed.append(candidate)
    if not allowed:
        finish(folder,manifest,records,dict(stage="development",outcome="no_feasible_candidate",selected=None,candidates=assessed,budget=plan["budget"],validation_started=False),True)
        atomic_json(OUTPUT/"decision.json",dict(approved=False,reason="no candidate passes representative short, recovery and refined robustness gates"))
        print("NO_FEASIBLE_CANDIDATE",len(eligible),"short feasible",flush=True);return
    best=min(allowed,key=lambda x:(*x["score"],x["candidate_id"]))
    selection=dict(schema="refinement-selection-1.1",candidate=best,baseline=proposed[0],active=active,validation=fresh,
        plan_sha256=sha(folder/"plan.json"),source_manifest_sha256=plan["source_manifest_sha256"],thresholds=active["thresholds"],eligible_candidate_ids=[x["candidate_id"] for x in allowed],
        rule="reused finite robust envelopes; representative domain/boundary counts and domain mean gates; long recovery gates; lexicographic score")
    atomic_json(folder/"selection.json",selection)
    improved=deepcopy(active);improved["base"]["controllers"][1]["parameters"]=best["parameters"]
    atomic_json(folder/"improved-active-config.json",improved)
    finish(folder,manifest,records,dict(stage="development",selected=best,candidates=assessed,budget=plan["budget"],selected_before_validation=True),True)
    print("FROZEN",json.dumps(best),flush=True)
    validate(OUTPUT/"validation",folder,plots=True)
    first.regressions();print("COMPLETE",flush=True)

if __name__=="__main__":main()
