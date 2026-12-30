"""Budgeted active stress testing of one frozen PID, with paired baselines and ablations."""
import argparse
from copy import deepcopy
import html
import json
from pathlib import Path
import time

from . import analysis_artifacts as artifacts
from .active_design import default_config, prepare, LABELS
from .active_sampling import choose, margins, signature, summarize
from .cli import write_csv
from .experiment import atomic_json, read_trace
from .tuning import checkpoint, run_cases, source_snapshot


def execute(output,value=None,*,plots=False,progress=None,should_cancel=None):
    plan=prepare(default_config() if value is None else value)
    c=plan["config"];records=[];decisions=[]
    checkpoint("主动测试协议已校验",records,plan["expected_runs"],progress,should_cancel)
    output,manifest=artifacts.begin(output,"active-search-1.1",c,plan["expected_runs"])
    manifest.update(design="paired finite LHS proposal pool; shared initial prefix; randomized method order",
        controller_policy="one frozen controller, no retuning",study_stage="development_pilot",
        budget_unit="one complete closed-loop evaluation; no shared result cache across methods; holdout separately charged")
    try:
        for name in ("inputs","runs"): (output/name).mkdir()
        atomic_json(output/"config.json",c);atomic_json(output/"plan.json",plan)
        atomic_json(output/"manifest.json",manifest);source_snapshot(output)
        candidate=dict(candidate_id=0,parameters=deepcopy(next(x["parameters"] for x in c["base"]["controllers"] if x["name"]==c["controller"])))
        for rep in plan["replicates"]:
            seed=rep["seed"]
            for method in rep["method_order"]:
                observations=[]
                for step in range(c["budget"]):
                    checkpoint(f"{seed} / {LABELS[method]} / {step+1}",records,plan["expected_runs"],progress,should_cancel)
                    start=time.perf_counter();index,decision=choose(rep["pool"],observations,method,c,seed)
                    selection_wall=time.perf_counter()-start
                    case=deepcopy(rep["pool"][index]);case["case_id"]=f"s{seed}_{method}_{step:03d}"
                    decision=dict(seed=seed,method=method,step=step+1,pool_index=index,observations_available=len(observations),**decision)
                    decisions.append(decision);atomic_json(output/"decisions.json",decisions)
                    started=time.perf_counter()
                    run_cases(output,c,[case],[candidate],records,manifest,"search",progress,should_cancel)
                    # Includes simulation, raw-trace and checkpoint I/O; named explicitly in protocol.
                    elapsed=time.perf_counter()-started
                    r=records[-1]
                    r.update(method=method,replicate_seed=seed,step=step+1,pool_index=index,unit_point=case["unit_point"],
                        decision=decision,selection_wall_s=selection_wall,simulation_wall_s=elapsed,
                        margins=margins(r["metrics"],c["thresholds"]))
                    r["signature"]=signature(read_trace(output,r),r)
                    atomic_json(output/f"runs/{r['case_id']}.json",r)
                    observations.append(r)
            # Holdout outcomes are evaluated only after this replicate's methods finish.
            for j,case in enumerate(rep["holdout"]):
                case=deepcopy(case);case["case_id"]=f"s{seed}_holdout_{j:03d}"
                run_cases(output,c,[case],[candidate],records,manifest,"holdout",progress,should_cancel)
                r=records[-1];r.update(method="holdout",replicate_seed=seed,step=j+1,pool_index=None,
                    unit_point=case["unit_point"],margins=margins(r["metrics"],c["thresholds"]),signature=None)
                atomic_json(output/f"runs/{r['case_id']}.json",r)
        summary=summarize(records,c)
        summary["budget"]=dict(expected_runs=plan["expected_runs"],actual_runs=len(records),
            search_runs=len(c["seeds"])*len(c["methods"])*c["budget"],holdout_runs=len(c["seeds"])*c["holdout_size"],
            intervals=len(records)*round(c["base"]["conditions"]["duration_s"]/c["base"]["conditions"]["dt_s"]))
        atomic_json(output/"summary.json",summary)
        write_csv(output/"summary.csv",[dict(case_id=r["case_id"],method=r["method"],seed=r["replicate_seed"],step=r["step"],
            subset=r["subset"],requirement=r["requirement"],signature=r["signature"],**r["metrics"]) for r in records])
        write_csv(output/"comparison.csv",[{k:v for k,v in g.items() if k not in ("worst_margins","constraints_found")} for g in summary["groups"]])
        checkpoint("保存主动测试图表和报告",records,plan["expected_runs"],progress,should_cancel)
        if plots:
            from .active_plots import build
            build(output,summary,records,c)
        report(output,c,summary)
        failed=sum(r["metrics"]["status"]!="completed" for r in records)
        artifacts.finish(output,manifest,records,failed)
        return output/"report.html",failed
    except BaseException as exc:
        artifacts.interrupted(output,manifest,records,sum(r["metrics"]["status"]!="completed" for r in records),exc)
        raise


def report(output,c,summary):
    rows="".join(f'<tr><td>{g["seed"]}</td><td>{LABELS[g["method"]]}</td><td>{g["evaluations"]}</td><td>{g["first_violation_at"] if g["first_violation_at"] is not None else "未找到（预算内）"}</td><td>{g["failure_types"]}</td><td>{len(g["constraints_found"])}</td><td>{g["run_failures"]}</td></tr>' for g in summary["groups"])
    archive="".join(f'<li>{LABELS[a["method"]]} / {a["seed"]} / {html.escape(a["signature"])}：<a href="{a["representative_trace"]}">{a["representative_case_id"]}</a>（{len(a["members"])}条）</li>' for a in summary["archive"])
    images="".join(f'<a href="figures/{p.stem}.svg"><img src="figures/{p.name}" loading="lazy"></a>' for p in sorted((output/"figures").glob("*.png")))
    (output/"report.html").write_text(f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>主动抗扰测试</title>
<style>body{{font:16px sans-serif;max-width:1350px;margin:auto;padding:24px;line-height:1.7}}td,th{{border:1px solid #ccc;padding:7px}}table{{border-collapse:collapse}}img{{max-width:100%}}pre{{white-space:pre-wrap}}</style>
<h1>ControlStressLab · 主动抗扰测试 / v1.1</h1><p>开发预实验。控制器参数全程冻结；不声称方法新颖、优于已有方法或鲁棒稳定。失败类型是人工声明的轨迹分桶，不等于物理失效机理。</p>
<p>同一重复共享候选工况池和初始输入，各方法独立支付初始化及全部仿真预算，无跨方法结果缓存。随机、空间覆盖与主动方法均在同一有限池中无放回选择；空间覆盖是最远点设计，并非完整网格或独立拉丁超立方基线。</p>
<p>搜索失败比例不能解释为运行风险。独立检查仅评估同一固定控制器，未参与采样决策，也不证明重新整定后的收益。计时含轨迹保存和检查点I/O；无计时优越性检验。</p>
<p><a href="config.json">声明协议</a> · <a href="plan.json">全部预定工况</a> · <a href="decisions.json">逐次选择依据</a> · <a href="comparison.csv">方法对照</a> · <a href="summary.csv">原始指标</a> · <a href="summary.json">全部结论</a> · <a href="checksums.json">文件校验</a></p>
<p>实际闭环评价 {summary['budget']['actual_runs']} 次；含独立检查 {summary['budget']['holdout_runs']} 次。初始工况计入各自预算。约束归一化余量=(指标−阈值)/阈值；阈值为0时分母取1，正值为违反。</p>
<table><tr><th>重复种子</th><th>方法</th><th>预算</th><th>首次违反位置</th><th>描述性失败类型</th><th>检出约束类别</th><th>运行失败</th></tr>{rows}</table>
{images}<h2>典型失败与原始数据</h2><ul>{archive}</ul><h2>独立检查</h2><pre>{html.escape(json.dumps(summary['holdout'],ensure_ascii=False,indent=2))}</pre></html>''',encoding="utf8")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config",type=Path);p.add_argument("--output",required=True,type=Path);p.add_argument("--plots",action="store_true")
    args=p.parse_args()
    try:
        saved,failed=execute(args.output,json.loads(args.config.read_text(encoding="utf-8-sig")) if args.config else None,plots=args.plots)
    except (ValueError,FileExistsError) as exc:p.error(str(exc))
    print(saved)
    if failed:p.exit(1,"存在运行失败，原始记录已保留\n")

if __name__=="__main__":main()
