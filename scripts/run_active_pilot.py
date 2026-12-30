"""Execute predeclared active-testing tasks, preserving every raw trajectory and plot."""
import argparse
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from controlstresslab.active import execute
from check_active_evidence import audit

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--output",type=Path,required=True)
    args=p.parse_args();args.output.mkdir(parents=True,exist_ok=False)
    all_results=[]
    for name in ("first-order","second-order","fourth-order"):
        config=json.loads((ROOT/"configs"/("active-"+name+".json")).read_text(encoding="utf8"))
        print("Running "+name,flush=True);folder=args.output/name
        execute(folder,config,plots=True)
        result=audit(folder)
        (args.output/(name+"-audit.json")).write_text(json.dumps(result,indent=2),encoding="utf8")
        if not result["passed"]:raise AssertionError(result)
        s=json.loads((folder/"summary.json").read_text(encoding="utf8"))
        all_results.append(dict(task=name,audit=result,budget=s["budget"],groups=s["groups"],holdout=s["holdout"]))
    (args.output/"pilot-summary.json").write_text(json.dumps(all_results,ensure_ascii=False,indent=2),encoding="utf8")
    print("Complete: "+str(args.output),flush=True)
