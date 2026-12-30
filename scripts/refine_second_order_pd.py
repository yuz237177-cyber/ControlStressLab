"""Sixth round: declared PD + fixed nominal feedforward, and scope diagnostics."""
from copy import deepcopy
import json
import refine_second_order_smooth_decay as engine
from controlstresslab import analysis_artifacts as artifacts
from controlstresslab.active_design import make_case
from controlstresslab.experiment import atomic_json, read_trace, sha
from controlstresslab.refinement import finish, validate
from controlstresslab.tuning import run_cases, source_snapshot

ROOT = engine.ROOT
OUTPUT = ROOT/"outputs/second-order-refinement-r6"


def diagnostics():
    source = OUTPUT/"search"
    selection = json.loads((source/"selection.json").read_text(encoding="utf8"))
    active = selection["active"]
    cases = []
    for delay in (0., .3):
        for kind in ("constant_load_positive", "constant_load_negative", "stiffness_under", "stiffness_over"):
            c = deepcopy(active)
            b = c["base"]
            b["conditions"].update(duration_s=120., noise_std=0.)
            b["disturbance"].update(kind="step", amplitude=(1. if kind.endswith("positive") else -1.) if kind.startswith("constant") else 0., start_s=2.)
            b["plant"]["stiffness_N_m"] = 3.2 if kind == "stiffness_under" else 4.8 if kind == "stiffness_over" else 4.
            case = make_case(c, {"conditions.measurement_delay_s": delay}, 74991, f"scope_{len(cases):03d}")
            case.update(family=kind, condition_index=len(cases))
            cases.append(case)
    folder, manifest = artifacts.begin(OUTPUT/"diagnostics", "refinement-scope-1.1", active, 16)
    records = []
    try:
        for name in ("inputs", "runs"): (folder/name).mkdir()
        atomic_json(folder/"selection.json", selection)
        atomic_json(folder/"plan.json", dict(cases=cases, expected_runs=16, selected_before_diagnostics=True,
            protocol_sha256=sha(ROOT/"docs/SECOND_ORDER_PD_FEEDFORWARD_PROTOCOL.md")))
        source_snapshot(folder)
        candidates = [dict(candidate_id=0, parameters=selection["baseline"]["parameters"]), dict(candidate_id=1, parameters=selection["candidate"]["parameters"])]
        run_cases(folder, active, cases, candidates, records, manifest, "scope_diagnostics", None, None)
        values = []
        for r in records:
            rows = read_trace(folder, r)
            tail = [abs(x["reference"]-x["output"]) for x in rows if x["time_s"] >= 110.]
            values.append(dict(case_id=r["case_id"], candidate_id=r["candidate_id"], family=r["family"], point=r["point"],
                final_10s_mean_abs_error=sum(tail)/len(tail), final_10s_max_abs_error=max(tail), trace_file=r["trace_file"]))
        finish(folder, manifest, records, dict(stage="scope_diagnostics", selection_sha256=sha(source/"selection.json"),
            cases=values, scope="beyond declared mass/pulse domain; tests reveal offset limitations, not training or population validation"), False)
    except BaseException as exc:
        artifacts.interrupted(folder, manifest, records, 0, exc)
        raise


if __name__ == "__main__":
    if engine.search(dict(output=OUTPUT, accepted=32, seed=71041, validation_seeds=[72101, 72102, 72103, 72104], boundary_seed=73991,
        disabled_integral=True, center=(1.2233199174326086, .45, 1.4453880462969275, .07216215638252074),
        protocol="SECOND_ORDER_PD_FEEDFORWARD_PROTOCOL.md", name="二阶脉冲抗扰 · PD与名义前馈（第六轮）")):
        print(validate(OUTPUT/"validation", OUTPUT/"search", plots=True), flush=True)
        engine.r4.OUTPUT = OUTPUT
        engine.r4.recovery()
        diagnostics()
