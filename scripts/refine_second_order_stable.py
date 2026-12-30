"""Second development round: finite internal-pole screening, then frozen paired checks."""
from copy import deepcopy
import json
import math
from pathlib import Path
import random
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from controlstresslab import analysis_artifacts as artifacts
from controlstresslab.experiment import atomic_json,sha
from controlstresslab.frequency_model import compile_model,pole_summary
from controlstresslab.refinement import default_config,prepare,select,finish,validate
from controlstresslab.tuning import run_cases,source_snapshot


def screen(base,parameters):
    grid=[(.5,0.),(.5,.3),(1.8,0.),(1.8,.3)]
    grid+= [(m,k*.02) for m in (.5,.825,1.15,1.475,1.8) for k in range(16) if (m,k*.02) not in grid]
    results=[]
    for mass,delay in grid:
        c=deepcopy(base);c["plant"]["mass_kg"]=mass;c["conditions"]["measurement_delay_s"]=delay
        c["controllers"][1]["parameters"]=parameters
        p=pole_summary(compile_model(c,"PID_aw"))
        results.append(dict(mass=mass,delay_s=delay,state=p["state"],radius=p["spectral_radius"],residual=p["eigen_residual"]))
        if p["state"]!="stable":return dict(passed=False,checked=len(results),points=results)
    return dict(passed=True,checked=len(results),points=results)


def main():
    root=ROOT/"outputs/second-order-refinement-r2"
    if root.exists():raise FileExistsError("不覆盖已有第二轮结果")
    root.mkdir(parents=True)
    c=default_config();c.update(global_candidates=65,local_candidates=0,parameter_seed=31041,
        validation_seeds=[32101,32102,32103,32104],boundary_seed=33991,
        ranges=dict(kp=[.1,8.],ki=[.1,8.],kd=[.05,6.],derivative_filter_s=[.02,.2]))
    plan=prepare(ROOT/"outputs/v1.1-pilot-2026-11-01/second-order",c)
    first=json.loads((ROOT/"outputs/second-order-refinement-r1/validation/results.json").read_text(encoding="utf8"))
    observed=set(plan["observed_input_sha256"])|{r["stimulus_sha256"] for r in first}
    assert observed.isdisjoint(x["input_sha256"] for x in plan["validation"])
    plan["observed_input_sha256"]=sorted(observed)
    base=plan["active"]["base"];original=deepcopy(base["controllers"][1]["parameters"])
    proposed=[dict(candidate_id=0,parameters=original,baseline=True)]
    logs=[dict(proposal="baseline",parameters=original,**screen(base,original))]
    rng=random.Random(c["parameter_seed"]);start=time.perf_counter()
    for proposal in range(4000):
        p=deepcopy(original)
        for key,(low,high) in c["ranges"].items():p[key]=math.exp(rng.uniform(math.log(low),math.log(high)))
        result=screen(base,p);logs.append(dict(proposal=proposal,parameters=p,**result))
        if result["passed"]:proposed.append(dict(candidate_id=len(proposed),parameters=p,baseline=False))
        if len(proposed)==65:break
    else:raise RuntimeError("满足有限稳定性筛选的候选不足，未放宽要求")
    atomic_json(root/"stability-screen.json",dict(proposals=len(logs)-1,matrix_evaluations=sum(x["checked"] for x in logs),
        wall_s=time.perf_counter()-start,source_sha256=sha(ROOT/"src/controlstresslab/frequency_model.py"),candidates=logs,
        scope="finite unsaturated internal-pole screening; not a continuous-domain or saturation stability guarantee"))
    folder,manifest=artifacts.begin(root/"search","refinement-search-1.1",c,plan["budget"]["search_runs"]);records=[]
    try:
        for name in ("inputs","runs"):(folder/name).mkdir()
        atomic_json(folder/"config.json",c);atomic_json(folder/"plan.json",plan);atomic_json(folder/"candidates.json",proposed)
        atomic_json(folder/"stability-screen.json",json.loads((root/"stability-screen.json").read_text(encoding="utf8")));source_snapshot(folder)
        run_cases(folder,plan["active"],plan["training"],proposed,records,manifest,"search",None,None)
        _,assessed=select(proposed,records,plan["active"]["thresholds"],len(plan["training"]))
        best=min((x for x in assessed if x["candidate_id"]!=0),key=lambda x:(*x["score"],x["candidate_id"]))
        selection=dict(schema="refinement-selection-1.1",candidate=best,baseline=proposed[0],active=plan["active"],validation=plan["validation"],
            plan_sha256=sha(folder/"plan.json"),source_manifest_sha256=plan["source_manifest_sha256"],thresholds=plan["active"]["thresholds"],
            rule="finite_grid_internal_stability_required; then invalid_runs; violating_cases; max/mean_positive_margin; mean_error; mean_variation; candidate_id",
            eligible_candidate_ids=[x["candidate_id"] for x in proposed[1:]],stability_screen_sha256=sha(folder/"stability-screen.json"))
        atomic_json(folder/"selection.json",selection)
        improved=deepcopy(plan["active"]);improved["base"]["controllers"][1]["parameters"]=best["parameters"]
        atomic_json(folder/"improved-active-config.json",improved)
        summary=dict(stage="development",selected=best,candidates=assessed,budget=plan["budget"],selected_before_validation=True,
            selection_sha256=sha(folder/"selection.json"),additional_cost="finite-matrix screening in stability-screen.json")
        finish(folder,manifest,records,summary,True)
    except BaseException as exc:
        artifacts.interrupted(folder,manifest,records,0,exc);raise
    print("Frozen",json.dumps(best),flush=True)
    print(validate(root/"validation",folder,plots=True),flush=True)

if __name__=="__main__":main()
