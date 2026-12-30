"""Counterexample-based PID refinement with an immutable selection and paired fresh checks."""
import argparse
from copy import deepcopy
import html
import itertools
import json
import math
from pathlib import Path
import random

from . import analysis_artifacts as artifacts
from .active_design import design, distance, make_case
from .active_sampling import margins
from .cli import write_csv
from .experiment import atomic_json, finite_tree, keys, load_result, sha
from .tuning import checkpoint, run_cases, source_snapshot
from .tuning_protocol import digest, input_payload, THRESHOLDS, _integer

RANGES=dict(kp=(2.,16.),ki=(.6,10.),kd=(.8,7.),derivative_filter_s=(.05,.25))


def default_config():
    return dict(schema="refinement-config-1.1",training_cases=16,global_candidates=80,local_candidates=32,
        parameter_seed=31031,ranges={k:list(v) for k,v in RANGES.items()},
        validation_seeds=[22101,22102,22103,22104],validation_per_seed=32,boundary_seed=23991,
        max_runs=2400,max_intervals=2_000_000)


def validate_config(value):
    finite_tree(value);keys(value,default_config(),"反例整定")
    c=deepcopy(value)
    if c["schema"]!="refinement-config-1.1":raise ValueError("未知反例整定协议")
    for name,low,high in (("training_cases",4,32),("global_candidates",8,128),("local_candidates",0,64),
        ("parameter_seed",0,2**32-1),("validation_per_seed",1,64),("boundary_seed",0,2**32-1),
        ("max_runs",1,4000),("max_intervals",1,2_000_000)):_integer(c[name],low,high,name)
    keys(c["ranges"],RANGES,"参数范围")
    for pair in c["ranges"].values():
        if not isinstance(pair,list) or len(pair)!=2 or any(type(x) not in (int,float) for x in pair) or not 0<pair[0]<pair[1]:raise ValueError("参数范围需要两个递增正实数")
    seeds=c["validation_seeds"]
    if not isinstance(seeds,list) or not 1<=len(seeds)<=8 or any(type(x) is not int or not 0<=x<2**32 for x in seeds) or len(set(seeds))!=len(seeds):raise ValueError("验证种子需为不重复的非负整数")
    return c


def source(folder):
    loaded=load_result(folder)
    if loaded["manifest"]["schema_version"]!="active-search-1.1" or loaded["verification"]!="校验通过" or not loaded["status"]["artifacts_complete"]:raise ValueError("来源须是完整且校验通过的主动测试")
    c=loaded["manifest"]["config"]
    if c["base"]["model"]!="second_order" or c["controller"]!="PID_aw":raise ValueError("本轮限定二阶对象的抗饱和PID")
    return loaded


def training_cases(loaded,count):
    unique={}
    for r in loaded["records"]:
        if digest(input_payload(r["run_config"]))!=r["stimulus_sha256"]:raise ValueError("输入指纹与原始配置不符")
        unique.setdefault(r["stimulus_sha256"],r)
    records=sorted(unique.values(),key=lambda r:r["stimulus_sha256"])
    if len(records)<count:raise ValueError("不同的开发输入不足")
    selected=[]
    def add(r):
        if r not in selected:selected.append(r)
    for key,metric in THRESHOLDS.items():
        limit=loaded["manifest"]["config"]["thresholds"][key]
        if limit is not None:
            add(max(records,key=lambda r: r["metrics"].get(metric) if type(r["metrics"].get(metric)) in (float,int) else 1e100))
    while len(selected)<count:
        remaining=[r for r in records if r not in selected]
        add(max(remaining,key=lambda r:min(distance(r["unit_point"],x["unit_point"]) for x in selected)))
    return [dict(case_id=f"train{i:03d}",family="counterexample",condition_index=i,input_index=0,
        point=deepcopy(r["point"]),seed=r["seed"],run_config=deepcopy(r["run_config"]),
        input_sha256=r["stimulus_sha256"],contract_sha256=r["contract_sha256"],original_case_id=r["case_id"])
        for i,r in enumerate(selected)]


def candidates(c,original,start=0,center=None):
    rng=random.Random(f"refinement-1.1|{c['parameter_seed']}|{start}")
    count=c["global_candidates"] if center is None else c["local_candidates"]
    result=[];seen=set()
    for i in range(count):
        for attempt in range(1000):
            p=deepcopy(original if center is None else center)
            if center is None and i==0:pass
            elif center is None and i<=5:p["derivative_filter_s"]=(.06,.1,.15,.2,.25)[i-1]
            else:
                for key,(low,high) in c["ranges"].items():
                    p[key]=(math.exp(rng.uniform(math.log(low),math.log(high))) if center is None
                            else min(high,max(low,math.exp(math.log(max(center[key],low))+rng.gauss(0,.25)))))
            signature=digest(p)
            if signature not in seen:break
        else:raise ValueError("候选生成无法去重")
        seen.add(signature);result.append(dict(candidate_id=start+i,parameters=p,baseline=start+i==0))
    return result


def score(records,thresholds):
    invalid=sum(r["metrics"]["status"]!="completed" or any(v is None for v in margins(r["metrics"],thresholds).values()) for r in records)
    violations=sum(bool(r["issues"]) for r in records)
    excess=[max(0.,v) for r in records for v in margins(r["metrics"],thresholds).values() if v is not None]
    valid=[r for r in records if r["metrics"]["status"]=="completed"]
    return [invalid,violations,max(excess,default=1e100),sum(excess)/max(1,len(excess)),
        sum(r["metrics"]["normalized_rmse"] for r in valid)/len(valid) if valid else 1e100,
        sum(r["metrics"]["input_variation_rate"] for r in valid)/len(valid) if valid else 1e100]


def select(candidates_,records,thresholds,expected):
    assessed=[]
    if any(r["subset"]!="search" for r in records):raise ValueError("选择器禁止接收验证指标")
    for candidate in candidates_:
        group=[r for r in records if r["candidate_id"]==candidate["candidate_id"]]
        if len(group)!=expected:raise ValueError("候选记录不完整，禁止选择")
        assessed.append(dict(**candidate,score=score(group,thresholds)))
    return min(assessed,key=lambda x:(*x["score"],x["candidate_id"])),assessed


def validation_cases(c,active,excluded):
    result=[];seen=set(excluded)
    for seed in c["validation_seeds"]:
        cases=design(active,seed,c["validation_per_seed"],"fresh",seen)
        for i,case in enumerate(cases):
            case.update(case_id=f"fresh_{seed}_{i:03d}",family="fresh_domain",condition_index=len(result))
            result.append(case);seen.add(case["input_sha256"])
    for i,levels in enumerate(itertools.product(*((a["low"],a["high"]) for a in active["axes"]))):
        case=make_case(active,dict(zip((a["key"] for a in active["axes"]),levels)),c["boundary_seed"],f"boundary_{i:03d}")
        if case["input_sha256"] in seen:raise ValueError("边界检查包含已观察输入，请改用新种子")
        case.update(family="boundary",condition_index=len(result));result.append(case);seen.add(case["input_sha256"])
    return result


def prepare(folder,value=None):
    c=validate_config(default_config() if value is None else value);loaded=source(folder)
    active=deepcopy(loaded["manifest"]["config"])
    training=training_cases(loaded,c["training_cases"])
    oldplan=json.loads((Path(folder)/"plan.json").read_text(encoding="utf8"))
    excluded={case["input_sha256"] for rep in oldplan["replicates"] for section in ("pool","holdout") for case in rep[section]}
    excluded.update(r["stimulus_sha256"] for r in loaded["records"])
    validation=validation_cases(c,active,excluded)
    search_runs=(c["global_candidates"]+c["local_candidates"])*len(training)
    total=search_runs+2*len(validation)
    intervals=total*round(active["base"]["conditions"]["duration_s"]/active["base"]["conditions"]["dt_s"])
    if total>c["max_runs"] or intervals>c["max_intervals"]:raise ValueError("开发与冻结后检查合计超过预算")
    return dict(config=c,active=active,training=training,validation=validation,
        source_manifest_sha256=sha(Path(folder)/"manifest.json"),source_checksums_sha256=sha(Path(folder)/"checksums.json"),
        observed_input_sha256=sorted(excluded),budget=dict(search_runs=search_runs,validation_runs=2*len(validation),total_runs=total,intervals=intervals))


def finish(output,manifest,records,summary,plots,validation=False):
    atomic_json(output/"summary.json",summary)
    write_csv(output/"summary.csv",[dict(case_id=r["case_id"],candidate_id=r["candidate_id"],family=r["family"],
        requirement=r["requirement"],**r["metrics"]) for r in records])
    if plots:
        from .refinement_plots import build
        build(output,summary,records,validation)
    figures="".join(f'<a href="figures/{p.stem}.svg"><img src="figures/{p.name}"></a>' for p in sorted((output/"figures").glob("*.png")))
    rows="".join(f'<tr><td><a href="{r["trace_file"]}">{r["case_id"]}</a></td><td>{r["requirement"]}</td><td>{r["metrics"]["normalized_rmse"]}</td><td>{r["metrics"]["saturation_fraction"]}</td><td>{r["metrics"]["input_variation_rate"]}</td></tr>' for r in records)
    (output/"report.html").write_text(f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>二阶反例整定</title>
<style>body{{font:16px sans-serif;max-width:1350px;margin:auto;padding:24px;line-height:1.7}}img{{max-width:100%}}td,th{{border:1px solid #ccc;padding:5px}}pre{{white-space:pre-wrap}}</style>
<h1>二阶任务 · {"冻结后的配对检查" if validation else "反例辅助PID整定"}</h1>
<p>对象范围、扰动、噪声、延迟、阈值和评价窗口保持原协议。仅整定PID与微分滤波；原始结果保留。全部是合成仿真，不构成真实故障率、总体优势或鲁棒稳定性证明。</p>
<p><a href="plan.json">输入计划</a> · <a href="summary.json">结论</a> · <a href="summary.csv">逐次指标</a> · <a href="manifest.json">来源</a> · <a href="checksums.json">文件校验</a></p>
<pre>{html.escape(json.dumps(summary,ensure_ascii=False,indent=2))}</pre>{figures}
<table><tr><th>原始轨迹</th><th>要求检查</th><th>归一化误差</th><th>饱和比例</th><th>动作变化率/s</th></tr>{rows}</table></html>''',encoding="utf8")
    failed=sum(r["metrics"]["status"]!="completed" for r in records)
    artifacts.finish(output,manifest,records,failed)
    return output/"report.html",failed


def search(output,folder,value=None,*,plots=False,progress=None,should_cancel=None):
    plan=prepare(folder,value);c=plan["config"];active=plan["active"]
    from .tuning_validation import check_unobserved
    check_unobserved(Path(output).resolve().parent,[x["input_sha256"] for x in plan["validation"]])
    checkpoint("反例整定协议已校验",[],plan["budget"]["search_runs"],progress,should_cancel)
    output,manifest=artifacts.begin(output,"refinement-search-1.1",c,plan["budget"]["search_runs"]);records=[]
    try:
        for name in ("inputs","runs"):(output/name).mkdir()
        atomic_json(output/"config.json",c);atomic_json(output/"plan.json",plan);source_snapshot(output)
        original=next(x["parameters"] for x in active["base"]["controllers"] if x["name"]==active["controller"])
        proposed=candidates(c,original)
        atomic_json(output/"candidates.json",proposed)
        run_cases(output,active,plan["training"],proposed,records,manifest,"search",progress,should_cancel)
        best,assessed=select(proposed,records,active["thresholds"],len(plan["training"]))
        local=candidates(c,original,len(proposed),best["parameters"])
        proposed+=local;atomic_json(output/"candidates.json",proposed)
        run_cases(output,active,plan["training"],local,records,manifest,"search",progress,should_cancel)
        best,assessed=select(proposed,records,active["thresholds"],len(plan["training"]))
        selection=dict(schema="refinement-selection-1.1",candidate=best,baseline=proposed[0],
            active=active,validation=plan["validation"],plan_sha256=sha(output/"plan.json"),
            source_manifest_sha256=plan["source_manifest_sha256"],thresholds=active["thresholds"],
            rule="invalid_runs; violating_cases; max_positive_margin; mean_positive_margin; mean_error; mean_variation; candidate_id")
        atomic_json(output/"selection.json",selection)
        improved=deepcopy(active)
        next(x for x in improved["base"]["controllers"] if x["name"]==active["controller"])["parameters"]=deepcopy(best["parameters"])
        atomic_json(output/"improved-active-config.json",improved)
        summary=dict(stage="development",selected=best,candidates=assessed,budget=plan["budget"],
            selected_before_validation=True,selection_sha256=sha(output/"selection.json"))
        return finish(output,manifest,records,summary,plots)
    except BaseException as exc:
        artifacts.interrupted(output,manifest,records,sum(r["metrics"]["status"]!="completed" for r in records),exc);raise


def comparison(records,baseline_id,improved_id,thresholds):
    def group_summary(group):
        return dict(runs=len(group),not_met=sum(any(x["kind"]=="not_met" for x in r["issues"]) for r in group),
            unsuccessful=sum(bool(r["issues"]) for r in group),run_failed=sum(r["metrics"]["status"]!="completed" for r in group),
            violations={key:sum(any(x["metric"]==metric and x["kind"]=="not_met" for x in r["issues"]) for r in group) for key,metric in THRESHOLDS.items()},
            mean={metric:sum(r["metrics"][metric] for r in group)/len(group) if group and all(r["metrics"][metric] is not None for r in group) else None for metric in THRESHOLDS.values()})
    result={}
    for family in sorted({r["family"] for r in records}):
        before=[r for r in records if r["family"]==family and r["candidate_id"]==baseline_id]
        after=[r for r in records if r["family"]==family and r["candidate_id"]==improved_id]
        if len(before)!=len(after):raise ValueError("配对检查记录不完整")
        pairs={r["stimulus_sha256"]:r for r in after}
        if set(pairs)!={r["stimulus_sha256"] for r in before}:raise ValueError("配对输入不一致")
        result[family]=dict(baseline=group_summary(before),improved=group_summary(after),
            repaired=sum(bool(r["issues"]) and not pairs[r["stimulus_sha256"]]["issues"] for r in before),
            regressed=sum(not r["issues"] and bool(pairs[r["stimulus_sha256"]]["issues"]) for r in before))
    return result


def validate(output,folder,*,plots=False,progress=None,should_cancel=None):
    loaded=load_result(folder)
    if loaded["manifest"]["schema_version"]!="refinement-search-1.1" or loaded["verification"]!="校验通过" or not loaded["status"]["artifacts_complete"]:raise ValueError("选择来源须完整且校验通过")
    selection=json.loads((Path(folder)/"selection.json").read_text(encoding="utf8"));plan=json.loads((Path(folder)/"plan.json").read_text(encoding="utf8"))
    if selection["plan_sha256"]!=sha(Path(folder)/"plan.json"):raise ValueError("选择依据与计划不一致")
    active=selection["active"];baseline=selection["baseline"];improved=deepcopy(selection["candidate"])
    # Distinct evaluation-role IDs even when the original candidate remains selected.
    baseline=dict(candidate_id=0,parameters=baseline["parameters"]);improved=dict(candidate_id=1,parameters=improved["parameters"])
    checkpoint("冻结后配对检查已校验",[],len(selection["validation"])*2,progress,should_cancel)
    output,manifest=artifacts.begin(output,"refinement-validation-1.1",active,len(selection["validation"])*2);records=[]
    try:
        from .tuning_validation import reserve_observations
        manifest["observation"]=reserve_observations(output.parent,[x["input_sha256"] for x in selection["validation"]],sha(Path(folder)/"selection.json"))
        manifest["selection_sha256"]=sha(Path(folder)/"selection.json")
        for name in ("inputs","runs"):(output/name).mkdir()
        atomic_json(output/"config.json",active);atomic_json(output/"selection.json",selection);atomic_json(output/"plan.json",plan);source_snapshot(output)
        run_cases(output,active,selection["validation"],[baseline,improved],records,manifest,"validation",progress,should_cancel)
        summary=dict(stage="frozen_validation",selection_sha256=manifest["selection_sha256"],
            baseline_parameters=baseline["parameters"],improved_parameters=improved["parameters"],
            groups=comparison(records,0,1,active["thresholds"]),budget=dict(actual_runs=len(records),reserved_runs=plan["budget"]["validation_runs"]),
            scope="paired finite synthetic checks; no_population_risk_or_novelty_claim; no_reselection")
        return finish(output,manifest,records,summary,plots,True)
    except BaseException as exc:
        artifacts.interrupted(output,manifest,records,sum(r["metrics"]["status"]!="completed" for r in records),exc);raise


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("stage",choices=("search","validate"));p.add_argument("--source",type=Path,required=True)
    p.add_argument("--config",type=Path);p.add_argument("--output",type=Path,required=True);p.add_argument("--plots",action="store_true");args=p.parse_args()
    if args.stage=="search":saved,failed=search(args.output,args.source,json.loads(args.config.read_text(encoding="utf-8-sig")) if args.config else None,plots=args.plots)
    else:
        if args.config:p.error("冻结后检查不接受替换配置")
        saved,failed=validate(args.output,args.source,plots=args.plots)
    print(saved)
    if failed:p.exit(1,"含运行失败，原始记录已保留\n")

if __name__=="__main__":main()
