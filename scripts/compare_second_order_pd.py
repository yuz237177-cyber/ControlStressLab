"""Reuse the rejected development search under a declared alternative objective.

Fresh post-freeze evidence determines availability, never parameter reselection.
"""
from copy import deepcopy
import json
import shutil
import refine_second_order_pd as pd
from controlstresslab import analysis_artifacts as artifacts
from controlstresslab.experiment import atomic_json, load_result, sha
from controlstresslab.refinement import finish, validate

ROOT = pd.ROOT
OUTPUT = ROOT/"outputs/second-order-pd-comparison"


def main():
    if OUTPUT.exists(): raise FileExistsError("不覆盖已观察比较")
    source = ROOT/"outputs/second-order-refinement-r6/search"
    loaded = load_result(source)
    assert loaded["verification"] == "校验通过" and loaded["status"]["artifacts_complete"]
    read = lambda name: json.loads((source/name).read_text(encoding="utf8"))
    old = read("summary.json")
    assert old["outcome"] == "no_feasible_candidate"
    plan = read("plan.json")
    records = read("results.json")
    candidates = old["candidates"]
    baseline = candidates[0]
    def violations(cid, metric):
        return sum(any(x["metric"] == metric for x in r["issues"]) for r in records if r["candidate_id"] == cid)
    pool = [c for c in candidates[1:] if c["score"][0] == 0 and c["decay_rate_per_s"] >= baseline["decay_rate_per_s"]*4 and
            c["score"][4] <= baseline["score"][4] and c["score"][5] <= baseline["score"][5] and all(
                violations(c["candidate_id"], m) <= violations(0, m) for m in ("saturation_fraction", "input_variation_rate"))]
    if not pool: raise RuntimeError("新比较目标也没有候选；不运行验证")
    best = min(pool, key=lambda c:(c["score"][4], c["score"][5], -c["decay_rate_per_s"], c["candidate_id"]))
    plan["comparison"] = dict(protocol_sha256=sha(ROOT/"docs/SECOND_ORDER_PD_COMPARISON_PROTOCOL.md"),
        reused_search=str(source), reused_manifest_sha256=sha(source/"manifest.json"), reused_checksums_sha256=sha(source/"checksums.json"),
        reused_development_runs=1056, new_development_runs=0, planned_new_runs=360,
        promotion="new domain not_met/saturation/action counts no worse; worst pulse and initial recovery no worse; all tails <= .01m; independent audit passed")
    plan["decay_policy"]["comparison_only"] = True
    folder, manifest = artifacts.begin(OUTPUT/"search", "refinement-search-1.1", plan["config"], len(records))
    manifest["development_reuse"] = plan["comparison"]
    for name in ("inputs", "runs", "source"): shutil.copytree(source/name, folder/name)
    for name in ("config.json", "candidates.json", "stability-screen.json"): shutil.copyfile(source/name, folder/name)
    atomic_json(folder/"plan.json", plan)
    selection = dict(schema="refinement-selection-1.1", candidate=best, baseline=read("candidates.json")[0],
        active=plan["active"], validation=plan["validation"], plan_sha256=sha(folder/"plan.json"), source_manifest_sha256=sha(source/"manifest.json"),
        thresholds=plan["active"]["thresholds"], eligible_candidate_ids=[best["candidate_id"]],
        qualified_ids=[c["candidate_id"] for c in pool], comparison_pool_ids=[c["candidate_id"] for c in pool], selected_tier=4,
        decay_policy=plan["decay_policy"], stability_screen_sha256=sha(folder/"stability-screen.json"),
        rule="DECLARED COMPARISON: reused rejected development; 4x decay, no worse mean error/action or sat/action violation counts; mean error then action then decay then ID; any-requirement count may increase")
    atomic_json(folder/"selection.json", selection)
    improved = deepcopy(plan["active"])
    improved["base"]["controllers"][1]["parameters"] = best["parameters"]
    improved["base"]["name"] = "二阶脉冲抗扰 · PD与名义前馈（比较候选）"
    atomic_json(folder/"improved-active-config.json", improved)
    finish(folder, manifest, records, dict(stage="reused_development_comparison", selected=best, candidates=candidates,
        budget=plan["budget"], selected_before_validation=True, selection_sha256=sha(folder/"selection.json"), development_reuse=plan["comparison"]), False)
    print("FROZEN COMPARISON", json.dumps(best), flush=True)
    print(validate(OUTPUT/"validation", folder, plots=True), flush=True)
    pd.engine.r4.OUTPUT = OUTPUT
    pd.engine.r4.recovery()
    pd.OUTPUT = OUTPUT
    pd.diagnostics()


if __name__ == "__main__": main()
