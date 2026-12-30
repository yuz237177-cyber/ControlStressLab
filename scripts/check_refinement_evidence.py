"""Independent PID/raw-metric, frozen-selection and paired-input audit; no product imports."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
from check_tuning_evidence import check_pid

METRICS={"error_max":"normalized_rmse","saturation_max":"saturation_fraction","variation_max":"input_variation_rate"}


def audit(search,validation):
    read=lambda path:json.loads(Path(path).read_text(encoding="utf8"))
    selection=read(search/"selection.json");plan=read(search/"plan.json");thresholds=selection["thresholds"]
    all_records=[]
    for folder in (search,validation):
        assert read(folder/"status.json")["artifacts_complete"]
        for name,h in read(folder/"checksums.json").items():assert hashlib.sha256((folder/name).read_bytes()).hexdigest()==h,name
        records=read(folder/"results.json");all_records.append(records)
        for r in records:
            with (folder/r["trace_file"]).open(encoding="utf8",newline="") as stream:raw=list(csv.DictReader(stream))
            rows=[{k:(float(v) if v else "") for k,v in row.items() if k not in ("action_taken","transition_completed")} for row in raw]
            payload=read(folder/r["input_file"])["payload"]
            check_pid(rows,r,payload)
            if r["metrics"]["status"]!="completed":continue
            window=[x for x in rows if x["time_s"]>=r["scenario"]["evaluation_start_s"]-1e-12 and x["interval_s"]>0]
            span=sum(x["interval_s"] for x in window)
            m=dict(normalized_rmse=math.sqrt(sum((x["reference"]-x["output"])**2*x["interval_s"] for x in window)/span)/r["reference_scale"],
                saturation_fraction=sum(x["interval_s"] for x in window if abs(x["requested_input"]-x["applied_input"])>1e-10)/span,
                input_variation_rate=sum(abs(b["applied_input"]-a["applied_input"]) for a,b in zip(window,window[1:]))/r["input_limit"]/(r["scenario"]["duration_s"]-r["scenario"]["evaluation_start_s"]))
            for key,value in m.items():assert math.isclose(value,r["metrics"][key],rel_tol=1e-10,abs_tol=1e-12),(r["case_id"],key)
            assert bool(r["issues"])==any(limit is not None and m[METRICS[key]]>limit for key,limit in thresholds.items())
    development,checks=all_records
    assert len(development)==plan["budget"]["search_runs"]
    assert len(checks)==plan["budget"]["validation_runs"]
    candidates=read(search/"candidates.json");scores=[]
    for candidate in candidates:
        group=[r for r in development if r["candidate_id"]==candidate["candidate_id"]]
        assert len(group)==plan["config"]["training_cases"]
        assert all(r["subset"]=="search" for r in group)
        for r in group:
            p=next(c["parameters"] for c in r["run_config"]["controllers"] if c["name"]=="PID_aw")
            assert p==candidate["parameters"]
        valid=[r for r in group if r["metrics"]["status"]=="completed"]
        excess=[max(0.,(r["metrics"][metric]-thresholds[key])/(thresholds[key] if thresholds[key]>0 else 1)) for r in valid for key,metric in METRICS.items() if thresholds[key] is not None]
        scores.append((len(group)-len(valid),sum(bool(r["issues"]) for r in group),max(excess,default=1e100),
            sum(excess)/max(1,len(excess)),sum(r["metrics"]["normalized_rmse"] for r in valid)/len(valid) if valid else 1e100,
            sum(r["metrics"]["input_variation_rate"] for r in valid)/len(valid) if valid else 1e100,candidate["candidate_id"]))
    eligible=set(selection.get("eligible_candidate_ids",(c["candidate_id"] for c in candidates)))
    assert min(x for x in scores if x[-1] in eligible)[-1]==selection["candidate"]["candidate_id"]
    if "stability_screen_sha256" in selection:
        assert hashlib.sha256((search/"stability-screen.json").read_bytes()).hexdigest()==selection["stability_screen_sha256"]
    assert hashlib.sha256((search/"plan.json").read_bytes()).hexdigest()==selection["plan_sha256"]
    assert (search/"selection.json").read_bytes()==(validation/"selection.json").read_bytes()
    assert set(r["stimulus_sha256"] for r in checks).isdisjoint(plan["observed_input_sha256"])
    before={r["stimulus_sha256"]:r for r in checks if r["candidate_id"]==0}
    after={r["stimulus_sha256"]:r for r in checks if r["candidate_id"]==1}
    assert set(before)==set(after)
    for h,b in before.items():
        a=after[h]
        assert b["scenario"]==a["scenario"] and b["input_sha256"]==a["input_sha256"]
        p=lambda r:next(x["parameters"] for x in r["run_config"]["controllers"] if x["name"]=="PID_aw")
        assert p(b)==selection["baseline"]["parameters"] and p(a)==selection["candidate"]["parameters"]
    summary=read(validation/"summary.json")
    for family,g in summary["groups"].items():
        for cid,role in ((0,"baseline"),(1,"improved")):
            group=[r for r in checks if r["family"]==family and r["candidate_id"]==cid]
            assert g[role]["runs"]==len(group)
            assert g[role]["unsuccessful"]==sum(bool(r["issues"]) for r in group)
            assert g[role]["violations"]=={key:sum(r["metrics"][metric] is not None and thresholds[key] is not None and r["metrics"][metric]>thresholds[key] for r in group) for key,metric in METRICS.items()}
    return dict(passed=True,development_runs=len(development),validation_runs=len(checks),paired_inputs=len(before),
        pid_metric_records=len(development)+len(checks),selected_candidate_id=selection["candidate"]["candidate_id"],
        selection_sha256=hashlib.sha256((search/"selection.json").read_bytes()).hexdigest(),
        scope="independent raw PID/metrics, candidate ranking, unchanged frozen receipt, input separation, pairing and budget audit; not hardware evidence")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--search",type=Path,required=True);p.add_argument("--validation",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    args=p.parse_args();result=audit(args.search,args.validation);args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2),encoding="utf8");print(json.dumps(result))
