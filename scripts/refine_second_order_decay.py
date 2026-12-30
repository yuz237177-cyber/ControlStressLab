"""Predeclared relative decay improvement; frozen new-input and nonlinear recovery checks."""
import argparse
from copy import deepcopy
import json
import math
from pathlib import Path
import random
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from controlstresslab import analysis_artifacts as artifacts
from controlstresslab.active_design import make_case
from controlstresslab.experiment import atomic_json, read_trace, sha
from controlstresslab.frequency_model import compile_model
from controlstresslab.refinement import default_config, prepare, select, finish, validate
from controlstresslab.stability import decay_summary, meets_decay
from controlstresslab.tuning import run_cases, source_snapshot

OUTPUT = ROOT / "outputs/second-order-refinement-r4"
RANGES = dict(kp=(.25, 4.), ki=(.15, 3.), kd=(.3, 4.), derivative_filter_s=(.04, .22))


def screen(base, parameters, required=None):
    grid = [(.5, 0), (.5, 15), (1.8, 0), (1.8, 15)]
    grid += [(m, d) for m in (.5, .825, 1.15, 1.475, 1.8) for d in range(16) if (m, d) not in grid]
    points = []
    for mass, delay in grid:
        c = deepcopy(base)
        c["plant"]["mass_kg"] = mass
        c["conditions"]["measurement_delay_s"] = delay * .02
        c["controllers"][1]["parameters"] = parameters
        p = decay_summary(compile_model(c, "PID_aw")["closed"]["A"], .02)
        points.append(dict(mass=mass, delay_s=delay*.02, **p))
        if not p["numerically_stable"] or required is not None and not meets_decay(p, required):
            return dict(passed=False, checked=len(points), points=points)
    return dict(passed=True, checked=len(points), points=points,
                worst_decay_rate_per_s=min(x["decay_rate_per_s"] for x in points))


def recovery_cases(active):
    result = []
    for mass in (.5, 1.8):
        for delay in (0., .3):
            for kind in ("initial_offset", "positive_saturation_pulse", "negative_saturation_pulse"):
                c = deepcopy(active)
                b = c["base"]
                b["conditions"].update(duration_s=120., noise_std=0., evaluation_start_s=.5)
                b["plant"].update(initial_output=.75 if kind == "initial_offset" else 0.,
                                  initial_velocity_m_s=-.3 if kind == "initial_offset" else 0.)
                b["reference"].update(amplitude=0. if kind == "initial_offset" else .5)
                b["disturbance"].update(kind="pulse", start_s=2., pulse_width_s=1.,
                                       amplitude=0. if kind == "initial_offset" else (10. if kind.startswith("positive") else -10.))
                case = make_case(c, {"plant.mass_kg": mass, "conditions.measurement_delay_s": delay}, 54991, f"recovery_{len(result):03d}")
                case.update(family=kind, condition_index=len(result), release_s=0. if kind == "initial_offset" else 3.)
                result.append(case)
    return result


def plot_search(folder, assessed, logs, baseline_rate, best):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    figures = folder / "figures"
    figures.mkdir()
    fig, ax = plt.subplots(figsize=(11, 5.5), layout="constrained")
    for x in assessed:
        ax.scatter(x["decay_rate_per_s"]/baseline_rate, x["score"][1], s=38, color="#738197", alpha=.65)
    ax.scatter(1., assessed[0]["score"][1], s=120, color="#e79545", label="R3 baseline")
    ax.scatter(best["decay_rate_per_s"]/baseline_rate, best["score"][1], s=190, marker="*", color="#168a71", label="Frozen R4")
    for k in (2, 4): ax.axvline(k, color="#8f9299", ls="--", lw=1)
    ax.set(xlabel="Worst finite-grid modal decay / R3 baseline", ylabel="Development cases violating requirements (of 16)",
           title="Faster decay required before performance ranking")
    ax.legend()
    for suffix in ("png", "svg"): fig.savefig(figures/f"decay-performance.{suffix}", dpi=160)
    plt.close(fig)
    ids = [0, best["candidate_id"]]
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.7), layout="constrained")
    values = []
    for cid in ids:
        entry = next(x for x in logs if x.get("candidate_id") == cid)
        values.append([[next(p["decay_rate_per_s"] for p in entry["points"] if p["mass"] == m and math.isclose(p["delay_s"], d*.02))
                        for d in range(16)] for m in (.5, .825, 1.15, 1.475, 1.8)])
    for ax, data, label in zip(axes, values, ("R3 baseline", "Frozen R4")):
        im = ax.imshow(data, origin="lower", aspect="auto", extent=(-.01, .31, .3375, 1.9625),
                       vmin=0, vmax=max(max(max(row) for row in a) for a in values), cmap="viridis")
        ax.set(xlabel="Fixed measurement delay / s", ylabel="Mass / kg", title=label)
        ax.set_yticks([.5, .825, 1.15, 1.475, 1.8])
    fig.colorbar(im, ax=axes, label="Modal decay rate / (1/s)")
    for suffix in ("png", "svg"): fig.savefig(figures/f"finite-grid-decay.{suffix}", dpi=160)
    plt.close(fig)


def search():
    if OUTPUT.exists(): raise FileExistsError("保留已有第四轮，禁止覆盖")
    OUTPUT.mkdir()
    c = default_config()
    c.update(global_candidates=97, local_candidates=0, parameter_seed=51041,
             validation_seeds=[52101, 52102, 52103, 52104], boundary_seed=53991,
             ranges={k:list(v) for k,v in RANGES.items()})
    plan = prepare(ROOT/"outputs/v1.1-pilot-2026-11-01/second-order", c)
    active = json.loads((ROOT/"configs/active-second-order-improved.json").read_text(encoding="utf8"))
    plan["active"] = active
    observed = set(plan["observed_input_sha256"])
    for r in (1, 2, 3):
        records = json.loads((ROOT/f"outputs/second-order-refinement-r{r}/validation/results.json").read_text(encoding="utf8"))
        observed.update(x["stimulus_sha256"] for x in records)
    assert observed.isdisjoint(x["input_sha256"] for x in plan["validation"])
    plan["observed_input_sha256"] = sorted(observed)
    plan["recovery"] = recovery_cases(active)
    plan["budget"].update(recovery_runs=24, recovery_intervals=144000, including_recovery_runs=1896, including_recovery_intervals=1267200)
    base = active["base"]
    original = deepcopy(base["controllers"][1]["parameters"])
    baseline = screen(base, original)
    assert baseline["passed"]
    rate = baseline["worst_decay_rate_per_s"]
    plan["decay_policy"] = dict(baseline_rate_per_s=rate, minimum_rate_per_s=2*rate, preferred_rate_per_s=4*rate,
                               minimum_ratio=2., preferred_ratio=4., protocol_sha256=sha(ROOT/"docs/SECOND_ORDER_DECAY_PROTOCOL.md"),
                               distribution="six ki multipliers; then alternating local clamped log-normal (sigma .6, ki center 4x) and global log-uniform",
                               ranges=RANGES, max_proposals=4000, required_accepted=96)
    atomic_json(OUTPUT/"preflight-plan.json", plan)
    proposed = [dict(candidate_id=0, parameters=original, baseline=True)]
    logs = [dict(proposal="baseline", candidate_id=0, parameters=original, **baseline)]
    rng = random.Random(51041)
    seen = {json.dumps(original, sort_keys=True)}
    started = time.perf_counter()
    for i in range(4000):
        p = deepcopy(original)
        if i < 6:
            p["ki"] *= (1.5, 2., 3., 4., 6., 8.)[i]
        else:
            for key, (lo, hi) in RANGES.items():
                center = original[key] * (4. if key == "ki" else 1.)
                p[key] = min(hi, max(lo, math.exp(rng.gauss(math.log(center), .6)))) if i % 2 == 0 else math.exp(rng.uniform(math.log(lo), math.log(hi)))
        signature = json.dumps(p, sort_keys=True)
        if signature in seen: continue
        seen.add(signature)
        result = screen(base, p, 2*rate)
        entry = dict(proposal=i, parameters=p, **result)
        if result["passed"]:
            entry["candidate_id"] = len(proposed)
            proposed.append(dict(candidate_id=len(proposed), parameters=p, baseline=False))
        logs.append(entry)
        if len(proposed) == 97: break
    cost = dict(proposals=len(logs)-1, matrix_evaluations=sum(x["checked"] for x in logs), wall_s=time.perf_counter()-started,
                minimum_rate_per_s=2*rate, candidates=logs,
                scope="finite fixed-delay unsaturated modal decay screening, no nonlinear or continuous-domain guarantee")
    atomic_json(OUTPUT/"stability-screen.json", cost)
    if len(proposed) != 97: raise RuntimeError("不足96个满足最低衰减要求的候选，停止且保留提案")
    folder, manifest = artifacts.begin(OUTPUT/"search", "refinement-search-1.1", c, plan["budget"]["search_runs"])
    records = []
    try:
        for name in ("inputs", "runs"): (folder/name).mkdir()
        atomic_json(folder/"config.json", c)
        atomic_json(folder/"plan.json", plan)
        atomic_json(folder/"candidates.json", proposed)
        atomic_json(folder/"stability-screen.json", cost)
        source_snapshot(folder)
        run_cases(folder, active, plan["training"], proposed, records, manifest, "search", None, None)
        _, assessed = select(proposed, records, active["thresholds"], len(plan["training"]))
        def violation_count(cid, metric):
            return sum(any(x["metric"] == metric for x in r["issues"]) for r in records if r["candidate_id"] == cid)
        qualified = []
        for x in assessed:
            entry = next(e for e in logs if e.get("candidate_id") == x["candidate_id"])
            x["decay_rate_per_s"] = entry["worst_decay_rate_per_s"]
            if x["candidate_id"] and x["score"][0] == 0 and x["score"][1] <= assessed[0]["score"][1] and all(
                    violation_count(x["candidate_id"], m) <= violation_count(0, m) for m in ("saturation_fraction", "input_variation_rate")):
                qualified.append(x)
        preferred = [x for x in qualified if x["decay_rate_per_s"] >= 4*rate]
        eligible = preferred or qualified
        if not eligible:
            atomic_json(folder/"no-selection.json", dict(reason="no candidate meets minimum decay and development non-regression", assessed=assessed))
            raise RuntimeError("无候选同时满足两倍衰减和开发不退步；不替换基线")
        best = min(eligible, key=lambda x:(*x["score"], x["candidate_id"]))
        selection = dict(schema="refinement-selection-1.1", candidate=best, baseline=proposed[0], active=active,
                         validation=plan["validation"], plan_sha256=sha(folder/"plan.json"), source_manifest_sha256=plan["source_manifest_sha256"],
                         thresholds=active["thresholds"], eligible_candidate_ids=[x["candidate_id"] for x in eligible],
                         rule="minimum 2x decay; development no regression in any/saturation/action violation count; prefer 4x if available; original lexicographic performance score",
                         stability_screen_sha256=sha(folder/"stability-screen.json"), decay_policy=plan["decay_policy"],
                         qualified_ids=[x["candidate_id"] for x in qualified], selected_tier=4 if preferred else 2)
        atomic_json(folder/"selection.json", selection)
        improved = deepcopy(active)
        improved["base"]["controllers"][1]["parameters"] = best["parameters"]
        improved["base"]["name"] = "二阶阶跃跟踪 · 衰减改善（第四轮）"
        atomic_json(folder/"improved-active-config.json", improved)
        plot_search(folder, assessed, logs, rate, best)
        finish(folder, manifest, records, dict(stage="development", selected=best, candidates=assessed, budget=plan["budget"],
                                              selected_before_validation=True, selection_sha256=sha(folder/"selection.json")), False)
    except BaseException as exc:
        artifacts.interrupted(folder, manifest, records, 0, exc)
        raise
    print("FROZEN", json.dumps(best), "tier", selection["selected_tier"], flush=True)


def recovery():
    search_folder = OUTPUT/"search"
    selection = json.loads((search_folder/"selection.json").read_text(encoding="utf8"))
    plan = json.loads((search_folder/"plan.json").read_text(encoding="utf8"))
    assert sha(search_folder/"plan.json") == selection["plan_sha256"]
    candidates = [dict(candidate_id=0, parameters=selection["baseline"]["parameters"]), dict(candidate_id=1, parameters=selection["candidate"]["parameters"])]
    folder, manifest = artifacts.begin(OUTPUT/"recovery", "refinement-recovery-1.1", selection["active"], 24)
    records = []
    try:
        for name in ("inputs", "runs"): (folder/name).mkdir()
        atomic_json(folder/"selection.json", selection)
        atomic_json(folder/"plan.json", plan)
        source_snapshot(folder)
        run_cases(folder, selection["active"], plan["recovery"], candidates, records, manifest, "recovery", None, None)
        summaries = []
        for r in records:
            rows = read_trace(folder, r)
            case = next(x for x in plan["recovery"] if r["case_id"] == f"c{r['candidate_id']}_{x['case_id']}")
            release = case["release_s"]
            outside = [x["time_s"] for x in rows if x["time_s"] >= release and abs(x["reference"]-x["output"]) > .01]
            sat = [x["time_s"] for x in rows if x["applied_input"] is not None and abs(x["requested_input"]-x["applied_input"]) > 1e-10]
            last = max(outside, default=None)
            recovery_time = max(release, last+.02) if last is not None and last < 120.-.02 else (release if last is None else None)
            summaries.append(dict(case_id=r["case_id"], candidate_id=r["candidate_id"], family=r["family"], point=r["point"],
                                  completed=r["metrics"]["status"] == "completed", observed_saturation=bool(sat), last_saturated_action_s=max(sat, default=None),
                                  release_s=release, sustained_band_entry_s=recovery_time,
                                  recovery_after_release_s=None if recovery_time is None else recovery_time-release,
                                  final_10s_max_abs_error=max(abs(x["reference"]-x["output"]) for x in rows if x["time_s"] >= 110.),
                                  peak_abs_output=max(abs(x["output"]) for x in rows), trace_file=r["trace_file"]))
        atomic_json(folder/"recovery-summary.json", dict(band_m=.01, horizon_s=120., noise_std=0., cases=summaries,
                    scope="finite nonlinear stress checks; beyond-domain pulses; full remaining record must stay in band; no global guarantee"))
        finish(folder, manifest, records, dict(stage="frozen_recovery", cases=summaries, selection_sha256=sha(search_folder/"selection.json")), False)
        print("RECOVERY", json.dumps(summaries), flush=True)
    except BaseException as exc:
        artifacts.interrupted(folder, manifest, records, 0, exc)
        raise


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage", choices=("all", "search", "validation", "recovery"), default="all")
    args = p.parse_args()
    if args.stage in ("all", "search"): search()
    if args.stage in ("all", "validation"): print(validate(OUTPUT/"validation", OUTPUT/"search", plots=True), flush=True)
    if args.stage in ("all", "recovery"): recovery()
