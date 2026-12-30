"""Third round: fixed nominal reference feedforward and pre-screened feedback parameters."""
from copy import deepcopy
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from controlstresslab import analysis_artifacts as artifacts
from controlstresslab.experiment import atomic_json,sha
from controlstresslab.refinement import default_config,prepare,select,finish,validate
from controlstresslab.tuning import run_cases,source_snapshot


def main():
    root=ROOT/"outputs/second-order-refinement-r3"
    if root.exists():raise FileExistsError("不覆盖已有第三轮结果")
    root.mkdir(parents=True)
    c=default_config();c.update(global_candidates=66,local_candidates=0,parameter_seed=31041,
        validation_seeds=[42101,42102,42103,42104],boundary_seed=43991,
        ranges=dict(kp=[.1,8.],ki=[.1,8.],kd=[.05,6.],derivative_filter_s=[.02,.2]))
    plan=prepare(ROOT/"outputs/v1.1-pilot-2026-11-01/second-order",c)
    observed=set(plan["observed_input_sha256"])
    for round_ in (1,2):
        previous=json.loads((ROOT/f"outputs/second-order-refinement-r{round_}/validation/results.json").read_text(encoding="utf8"))
        observed.update(r["stimulus_sha256"] for r in previous)
    assert observed.isdisjoint(x["input_sha256"] for x in plan["validation"])
    plan["observed_input_sha256"]=sorted(observed)
    old=ROOT/"outputs/second-order-refinement-r2/search"
    previous=json.loads((old/"selection.json").read_text(encoding="utf8"))
    screened=json.loads((old/"candidates.json").read_text(encoding="utf8"))
    original=deepcopy(plan["active"]["base"]["controllers"][1]["parameters"])
    proposed=[dict(candidate_id=0,parameters=original,baseline=True),dict(candidate_id=1,parameters=previous["candidate"]["parameters"],baseline=False)]
    gain=plan["active"]["base"]["plant"]["stiffness_N_m"]
    for old_candidate in screened[1:]:
        parameters={**old_candidate["parameters"],"reference_feedforward_gain":gain}
        proposed.append(dict(candidate_id=len(proposed),parameters=parameters,baseline=False,
            feedback_candidate_id=old_candidate["candidate_id"]))
    folder,manifest=artifacts.begin(root/"search","refinement-search-1.1",c,plan["budget"]["search_runs"]);records=[]
    try:
        for name in ("inputs","runs"):(folder/name).mkdir()
        atomic_json(folder/"config.json",c);atomic_json(folder/"plan.json",plan);atomic_json(folder/"candidates.json",proposed);source_snapshot(folder)
        screen=json.loads((old/"stability-screen.json").read_text(encoding="utf8"))
        screen["reuse"]=dict(source_sha256=sha(old/"stability-screen.json"),explanation="reference-only feedforward leaves unsaturated internal feedback poles unchanged; nonlinear time checks are paid again")
        atomic_json(folder/"stability-screen.json",screen)
        run_cases(folder,plan["active"],plan["training"],proposed,records,manifest,"search",None,None)
        _,assessed=select(proposed,records,plan["active"]["thresholds"],len(plan["training"]))
        best=min((x for x in assessed if x["candidate_id"]>=2),key=lambda x:(*x["score"],x["candidate_id"]))
        selection=dict(schema="refinement-selection-1.1",candidate=best,baseline=proposed[0],active=plan["active"],validation=plan["validation"],
            plan_sha256=sha(folder/"plan.json"),source_manifest_sha256=plan["source_manifest_sha256"],thresholds=plan["active"]["thresholds"],
            rule="fixed_nominal_reference_feedforward + pre-screened stable feedback; then invalid_runs; violating_cases; max/mean_positive_margin; mean_error; mean_variation; candidate_id",
            eligible_candidate_ids=list(range(2,len(proposed))),stability_screen_sha256=sha(folder/"stability-screen.json"))
        atomic_json(folder/"selection.json",selection)
        improved=deepcopy(plan["active"]);improved["base"]["controllers"][1]["parameters"]=best["parameters"]
        atomic_json(folder/"improved-active-config.json",improved)
        summary=dict(stage="development",selected=best,candidates=assessed,budget=plan["budget"],selected_before_validation=True,selection_sha256=sha(folder/"selection.json"))
        finish(folder,manifest,records,summary,True)
    except BaseException as exc:artifacts.interrupted(folder,manifest,records,0,exc);raise
    print("Frozen",json.dumps(best),flush=True);print(validate(root/"validation",folder,plots=True),flush=True)

if __name__=="__main__":main()
