"""Repair an export interrupted by a scientifically valid no-selection outcome.

Existing raw trajectories and metrics are verified and preserved, never rerun.
"""
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"src"))
from controlstresslab.experiment import atomic_json, sha
from controlstresslab.refinement import finish


def main():
    root = ROOT/"outputs/second-order-refinement-r5"
    folder = root/"search"
    read = lambda name: json.loads((folder/name).read_text(encoding="utf8"))
    status, manifest = read("status.json"), read("manifest.json")
    if status["artifacts_complete"]: raise ValueError("已完整，禁止重写")
    plan = read("plan.json")
    result = read("no-selection.json")
    records = [json.loads(p.read_text(encoding="utf8")) for p in sorted((folder/"runs").glob("*.json"))]
    assert len(records) == manifest["expected_runs"] == plan["budget"]["search_runs"] == 2080
    pairs = {(r["candidate_id"], r["stimulus_sha256"]) for r in records}
    assert pairs == {(c["candidate_id"], case["input_sha256"]) for c in read("candidates.json") for case in plan["training"]}
    for r in records:
        assert sha(folder/r["trace_file"]) == r["trace_file_sha256"]
        assert sha(folder/r["input_file"]) == r["input_sha256"]
        assert r["metrics"]["status"] == "completed"
    atomic_json(root/"export-interruption-preserved.json", dict(status=status, manifest=manifest,
                reason="old script treated completed no-feasible-candidate as exception; finalization only, no metric/parameter changes"))
    manifest.update(execution_complete=True, requirements_met=False, outcome="no_feasible_candidate")
    finish(folder, manifest, records, dict(stage="development", outcome="no_feasible_candidate", selected=None,
        candidates=result["candidates"], budget=plan["budget"], actual_runs=len(records), validation_started=False), False)
    print("Complete no-selection evidence preserved:", len(records))


if __name__ == "__main__": main()
