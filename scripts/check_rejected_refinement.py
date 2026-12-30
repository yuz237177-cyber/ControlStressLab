"""Independent raw-PID, metrics and pole audit for a completed rejected search."""
import csv
import hashlib
import json
import math
from pathlib import Path
import sys
import numpy as np
from check_decay_refinement import physical_matrix
from check_tuning_evidence import check_pid


def main(folder, output):
    if output.exists(): raise FileExistsError(output)
    read = lambda name: json.loads((folder/name).read_text(encoding="utf8"))
    for name, h in read("checksums.json").items():
        assert hashlib.sha256((folder/name).read_bytes()).hexdigest() == h
    assert read("status.json")["artifacts_complete"]
    summary, plan = read("summary.json"), read("plan.json")
    assert summary["outcome"] == "no_feasible_candidate" and summary["selected"] is None
    assert not (folder/"selection.json").exists()
    records, candidates = read("results.json"), read("candidates.json")
    assert len(records) == plan["budget"]["search_runs"]
    thresholds = plan["active"]["thresholds"]
    metrics = {"error_max":"normalized_rmse", "saturation_max":"saturation_fraction", "variation_max":"input_variation_rate"}
    for r in records:
        with (folder/r["trace_file"]).open(encoding="utf8", newline="") as stream: raw=list(csv.DictReader(stream))
        rows=[{k:(float(v) if v else "") for k,v in row.items() if k not in ("action_taken", "transition_completed")} for row in raw]
        check_pid(rows, r, read(r["input_file"])["payload"])
        window = [x for x in rows if x["time_s"] >= .5-1e-12 and x["interval_s"] > 0]
        duration = sum(x["interval_s"] for x in window)
        values = dict(normalized_rmse=math.sqrt(sum((x["reference"]-x["output"])**2*x["interval_s"] for x in window)/duration)/.5,
            saturation_fraction=sum(x["interval_s"] for x in window if abs(x["requested_input"]-x["applied_input"]) > 1e-10)/duration,
            input_variation_rate=sum(abs(b["applied_input"]-a["applied_input"]) for a,b in zip(window,window[1:]))/5./11.5)
        for key, value in values.items(): assert math.isclose(value, r["metrics"][key], rel_tol=1e-10, abs_tol=1e-12)
        assert bool(r["issues"]) == any(values[m] > thresholds[k] for k,m in metrics.items())
    counts = {c["candidate_id"]:sum(bool(r["issues"]) for r in records if r["candidate_id"] == c["candidate_id"]) for c in candidates}
    assert all(v > counts[0] for cid,v in counts.items() if cid != 0)
    matrices = 0
    for entry in read("stability-screen.json")["candidates"]:
        if not entry["passed"]: continue
        for point in entry["points"]:
            a=physical_matrix(point["mass"], round(point["delay_s"]/.02), entry["parameters"], .02, plan["active"]["base"]["plant"])
            assert abs(max(abs(np.linalg.eigvals(a)))-point["spectral_radius"]) < 1e-9
            matrices += 1
    result=dict(passed=True, raw_pid_metric_records=len(records), matrices_compared=matrices,
        baseline_violations=counts[0], best_proposed_violations=min(v for cid,v in counts.items() if cid != 0),
        selection_absent=True, validation_started=False, scope="finite rejected search, not a proof no possible controller exists")
    output.write_text(json.dumps(result, indent=2), encoding="utf8")
    print(json.dumps(result))


if __name__ == "__main__": main(Path(sys.argv[1]), Path(sys.argv[2]))
