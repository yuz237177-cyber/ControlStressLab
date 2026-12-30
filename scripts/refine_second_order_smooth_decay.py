"""Fifth round: control Nyquist noise amplification before frozen decay validation."""
from copy import deepcopy
import json
import math
import random
import time
import refine_second_order_decay as r4
from controlstresslab import analysis_artifacts as artifacts
from controlstresslab.experiment import atomic_json, sha
from controlstresslab.refinement import default_config, prepare, training_cases, select, finish, validate
from controlstresslab.tuning import run_cases, source_snapshot

ROOT = r4.ROOT
OUTPUT = ROOT/"outputs/second-order-refinement-r5"
RANGES = dict(kp=(.8, 2.2), ki=(.25, 1.), kd=(1.2, 2.4), derivative_filter_s=(.06, .16))


def nyquist(p):
    return p["kp"] + p["ki"]*.02/2 + 2*p["kd"]*math.tanh(.02/(2*p["derivative_filter_s"]))/ .02


def search(settings=None):
    settings = settings or {}
    output = settings.get("output", OUTPUT)
    count = settings.get("accepted", 64)
    seed = settings.get("seed", 61041)
    ranges = settings.get("ranges", RANGES)
    validation_seeds = settings.get("validation_seeds", [62101, 62102, 62103, 62104])
    boundary_seed = settings.get("boundary_seed", 63991)
    protocol = settings.get("protocol", "SECOND_ORDER_SMOOTH_DECAY_PROTOCOL.md")
    center_values = settings.get("center", (1.6, .45, 1.8, .09))
    disabled_integral = settings.get("disabled_integral", False)
    if output.exists() and any(output.iterdir()): raise FileExistsError("保留已有结果")
    output.mkdir(exist_ok=True)
    c = default_config()
    c.update(global_candidates=count+1, local_candidates=0, training_cases=32, parameter_seed=seed,
             validation_seeds=validation_seeds, boundary_seed=boundary_seed, ranges={k:list(v) for k,v in ranges.items()})
    plan = prepare(ROOT/"outputs/v1.1-pilot-2026-11-01/second-order", c)
    active = json.loads((ROOT/"configs/active-second-order-improved.json").read_text(encoding="utf8"))
    previous = json.loads((ROOT/"outputs/second-order-refinement-r4/search/plan.json").read_text(encoding="utf8"))
    plan["training"] = previous["training"]
    observed = set(plan["observed_input_sha256"])
    for i in (1, 2, 3, 4):
        records = json.loads((ROOT/f"outputs/second-order-refinement-r{i}/validation/results.json").read_text(encoding="utf8"))
        observed.update(r["stimulus_sha256"] for r in records)
        if i == 4:
            baseline_records = [dict(**r, unit_point=[(r["point"][a["key"]]-a["low"])/(a["high"]-a["low"]) for a in active["axes"]])
                                for r in records if r["candidate_id"] == 0]
            extra = training_cases(dict(records=baseline_records, manifest=dict(config=active)), 16)
            for index, case in enumerate(extra): case.update(case_id=f"r4_observed_{index:03d}", condition_index=16+index)
            plan["training"] += extra
    assert len({x["input_sha256"] for x in plan["training"]}) == 32
    assert observed.isdisjoint(x["input_sha256"] for x in plan["validation"])
    plan["observed_input_sha256"] = sorted(observed)
    plan["active"] = active
    plan["recovery"] = r4.recovery_cases(active)
    total_runs = plan["budget"]["total_runs"]+24
    total_intervals = plan["budget"]["intervals"]+144000
    plan["budget"].update(recovery_runs=24, recovery_intervals=144000, including_recovery_runs=total_runs, including_recovery_intervals=total_intervals)
    if disabled_integral:
        plan["budget"].update(diagnostics_runs=16, diagnostics_intervals=96000,
                              including_all_runs=total_runs+16, including_all_intervals=total_intervals+96000)
    base = active["base"]
    original = deepcopy(base["controllers"][1]["parameters"])
    baseline = r4.screen(base, original)
    rate = baseline["worst_decay_rate_per_s"]
    cap = nyquist(original)
    plan["decay_policy"] = dict(baseline_rate_per_s=rate, minimum_rate_per_s=2*rate, preferred_rate_per_s=4*rate,
        minimum_ratio=2., preferred_ratio=4., nyquist_gain_cap=cap, protocol_sha256=sha(ROOT/"docs"/protocol),
        max_proposals=4000, required_accepted=count, integral_disabled=disabled_integral,
        note="Nyquist proxy is not an all-frequency noise or action guarantee")
    atomic_json(output/"preflight-plan.json", plan)
    proposed = [dict(candidate_id=0, parameters=original, baseline=True)]
    logs = [dict(proposal="baseline", candidate_id=0, parameters=original, nyquist_gain=cap, **baseline)]
    rng = random.Random(seed)
    seen = {json.dumps(original, sort_keys=True)}
    started = time.perf_counter()
    for i in range(4000):
        p = deepcopy(original)
        if not (disabled_integral and i == 0):
            for (key, (lo, hi)), center in zip(ranges.items(), center_values):
                if disabled_integral and key == "ki": continue
                p[key] = min(hi, max(lo, math.exp(rng.gauss(math.log(center), .25)))) if i % 2 == 0 else math.exp(rng.uniform(math.log(lo), math.log(hi)))
        if disabled_integral: p["ki"] = 0.
        signature = json.dumps(p, sort_keys=True)
        if signature in seen: continue
        seen.add(signature)
        gain = nyquist(p)
        result = r4.screen(base, p, 2*rate) if gain <= cap else dict(passed=False, checked=0, points=[], rejected_by="nyquist_proxy")
        entry = dict(proposal=i, parameters=p, nyquist_gain=gain, **result)
        if result["passed"]:
            entry["candidate_id"] = len(proposed)
            proposed.append(dict(candidate_id=len(proposed), parameters=p, baseline=False))
        logs.append(entry)
        if len(proposed) == count+1: break
    cost = dict(proposals=len(logs)-1, matrix_evaluations=sum(x["checked"] for x in logs), wall_s=time.perf_counter()-started,
                minimum_rate_per_s=2*rate, nyquist_gain_cap=cap, candidates=logs, scope="finite unsaturated decay and Nyquist proxy screening")
    atomic_json(output/"stability-screen.json", cost)
    if len(proposed) != count+1: raise RuntimeError("合格提案不足，不降低条件")
    folder, manifest = artifacts.begin(output/"search", "refinement-search-1.1", c, plan["budget"]["search_runs"])
    records = []
    try:
        for name in ("inputs", "runs"): (folder/name).mkdir()
        for name, value in (("config", c), ("plan", plan), ("candidates", proposed), ("stability-screen", cost)):
            atomic_json(folder/f"{name}.json", value)
        source_snapshot(folder)
        run_cases(folder, active, plan["training"], proposed, records, manifest, "search", None, None)
        _, assessed = select(proposed, records, active["thresholds"], 32)
        def violations(cid, metric):
            return sum(any(x["metric"] == metric for x in r["issues"]) for r in records if r["candidate_id"] == cid)
        qualified = []
        for x in assessed:
            x["decay_rate_per_s"] = next(e["worst_decay_rate_per_s"] for e in logs if e.get("candidate_id") == x["candidate_id"])
            if x["candidate_id"] and x["score"][0] == 0 and x["score"][1] <= assessed[0]["score"][1] and all(
                    violations(x["candidate_id"], m) <= violations(0, m) for m in ("saturation_fraction", "input_variation_rate")):
                qualified.append(x)
        preferred = [x for x in qualified if x["decay_rate_per_s"] >= 4*rate]
        eligible = preferred or qualified
        if not eligible:
            atomic_json(folder/"no-selection.json", dict(reason="no candidate meets decay plus development requirements", candidates=assessed))
            manifest.update(execution_complete=True, requirements_met=False, outcome="no_feasible_candidate")
            finish(folder, manifest, records, dict(stage="development", outcome="no_feasible_candidate", selected=None,
                   candidates=assessed, budget=plan["budget"], actual_runs=len(records), validation_started=False), False)
            print("NO_FEASIBLE_CANDIDATE", flush=True)
            return False
        best = min(eligible, key=lambda x:(*x["score"], x["candidate_id"]))
        selection = dict(schema="refinement-selection-1.1", candidate=best, baseline=proposed[0], active=active, validation=plan["validation"],
            plan_sha256=sha(folder/"plan.json"), source_manifest_sha256=plan["source_manifest_sha256"], thresholds=active["thresholds"],
            eligible_candidate_ids=[x["candidate_id"] for x in eligible], qualified_ids=[x["candidate_id"] for x in qualified],
            selected_tier=4 if preferred else 2, decay_policy=plan["decay_policy"], stability_screen_sha256=sha(folder/"stability-screen.json"),
            rule="minimum 2x decay, Nyquist cap, development no regression in any/saturation/action violation count; prefer 4x if available; original performance score")
        atomic_json(folder/"selection.json", selection)
        improved = deepcopy(active)
        improved["base"]["controllers"][1]["parameters"] = best["parameters"]
        improved["base"]["name"] = settings.get("name", "二阶阶跃跟踪 · 平稳衰减改善（第五轮）")
        atomic_json(folder/"improved-active-config.json", improved)
        finish(folder, manifest, records, dict(stage="development", selected=best, candidates=assessed, budget=plan["budget"],
                selected_before_validation=True, selection_sha256=sha(folder/"selection.json")), False)
        print("FROZEN", json.dumps(best), "tier", selection["selected_tier"], flush=True)
        return True
    except BaseException as exc:
        artifacts.interrupted(folder, manifest, records, 0, exc)
        raise


if __name__ == "__main__":
    if search():
        print(validate(OUTPUT/"validation", OUTPUT/"search", plots=True), flush=True)
        r4.OUTPUT = OUTPUT
        r4.recovery()
