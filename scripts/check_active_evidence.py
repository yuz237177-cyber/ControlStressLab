"""Independent stdlib audit: no product imports or hidden simulations."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

METRICS={"error_max":"normalized_rmse","saturation_max":"saturation_fraction","variation_max":"input_variation_rate"}


def audit(folder):
    folder=Path(folder)
    read=lambda name:json.loads((folder/name).read_text(encoding="utf8"))
    c=read("config.json");plan=read("plan.json");s=read("summary.json");records=read("results.json");decisions=read("decisions.json")
    errors=[]
    def check(condition,message):
        if not condition:errors.append(message)
    check(read("status.json")["artifacts_complete"],"incomplete")
    for name,h in read("checksums.json").items():check(hashlib.sha256((folder/name).read_bytes()).hexdigest()==h,"hash:"+name)
    expected=len(c["seeds"])*(len(c["methods"])*c["budget"]+c["holdout_size"])
    check(len(records)==expected==s["budget"]["actual_runs"]==plan["expected_runs"],"total budget")
    check(len(decisions)==len(c["seeds"])*len(c["methods"])*c["budget"],"decision count")
    for seed in c["seeds"]:
        rep=next(x for x in plan["replicates"] if x["seed"]==seed)
        check({x["input_sha256"] for x in rep["pool"]}.isdisjoint(x["input_sha256"] for x in rep["holdout"]),"holdout pool overlap")
        prefix=None
        for method in c["methods"]:
            group=sorted((r for r in records if r["method"]==method and r["replicate_seed"]==seed),key=lambda r:r["step"])
            check(len(group)==c["budget"],"method budget")
            check(len({r["pool_index"] for r in group})==c["budget"],"duplicate evaluation")
            values=[r["stimulus_sha256"] for r in group[:c["initial"]]]
            if prefix is None:prefix=values
            check(values==prefix,"unequal initial inputs")
            for i,r in enumerate(group):
                check(r["decision"]["observations_available"]==i,"future observations")
                check(r["stimulus_sha256"]==rep["pool"][r["pool_index"]]["input_sha256"],"selected input mismatch")
                check(r["run_config"]["controllers"]==c["base"]["controllers"],"controller modified")
                check(any(d==r["decision"] for d in decisions),"decision journal mismatch")
    for r in records:
        if r["metrics"]["status"]!="completed":continue
        with (folder/r["trace_file"]).open(encoding="utf8",newline="") as stream:rows=list(csv.DictReader(stream))
        from check_tuning_evidence import check_pid
        pid_rows=[{k:(float(v) if v else "") for k,v in row.items() if k not in ("action_taken","transition_completed")} for row in rows]
        payload=read(r["input_file"])["payload"]
        check_pid(pid_rows,r,payload)
        start=r["scenario"]["evaluation_start_s"]
        rows=[{k:(float(v) if v else None) for k,v in row.items() if k not in ("action_taken","transition_completed")} for row in rows]
        rows=[x for x in rows if x["time_s"]>=start-1e-12 and x["interval_s"]>0]
        span=sum(x["interval_s"] for x in rows)
        metrics=dict(normalized_rmse=math.sqrt(sum((x["reference"]-x["output"])**2*x["interval_s"] for x in rows)/span)/r["reference_scale"],
            saturation_fraction=sum(x["interval_s"] for x in rows if abs(x["requested_input"]-x["applied_input"])>1e-10)/span,
            input_variation_rate=sum(abs(b["applied_input"]-a["applied_input"]) for a,b in zip(rows,rows[1:]))/r["input_limit"]/(r["scenario"]["duration_s"]-start))
        for key,metric in METRICS.items():
            check(math.isclose(metrics[metric],r["metrics"][metric],rel_tol=1e-10,abs_tol=1e-12),r["case_id"]+":"+metric)
            limit=c["thresholds"][key]
            if limit is not None:check(math.isclose((metrics[metric]-limit)/(limit if limit>0 else 1),r["margins"][key],rel_tol=1e-10,abs_tol=1e-12),"margin")
    for g in s["groups"]:
        group=[r for r in records if r["replicate_seed"]==g["seed"] and r["method"]==g["method"]]
        check(g["failure_types"]==len({r["signature"] for r in group if r["signature"]}),"failure types")
        check(g["violating_runs"]==sum(any(x is not None and x>0 for x in r["margins"].values()) for r in group),"violation count")
    return dict(passed=not errors,errors=errors,records=len(records),decisions=len(decisions),
        pid_replayed_records=sum(r["metrics"]["status"]=="completed" for r in records),
        scope="independent PID, raw-metric, budget and journal audit; no acquisition-algorithm or physical-truth certification")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--suite",required=True,type=Path);p.add_argument("--output",required=True,type=Path)
    args=p.parse_args();result=audit(args.suite);args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2),encoding="utf8");print(json.dumps(result));raise SystemExit(0 if result["passed"] else 1)
