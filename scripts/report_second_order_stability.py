"""Preserve paired stability/recovery evidence, including rejected alternatives."""
from copy import deepcopy
import csv
import hashlib
import html
import json
from pathlib import Path
import shutil
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"src"))
from controlstresslab.experiment import atomic_json, sha


def read(path): return json.loads(path.read_text(encoding="utf8"))


def traces(folder, record):
    with (folder/record["trace_file"]).open(encoding="utf8", newline="") as f:
        return [{k:float(v) if v and k not in ("action_taken", "transition_completed") else v for k,v in row.items()} for row in csv.DictReader(f)]


def recovery_stats(root):
    cases=read(root/"recovery/recovery-summary.json")["cases"]
    result={}
    for cid, role in ((0,"baseline"),(1,"candidate")):
        groups={}
        for name in ("pulse","initial"):
            g=[x for x in cases if x["candidate_id"] == cid and ("pulse" in x["family"] if name == "pulse" else x["family"] == "initial_offset")]
            groups[name]=dict(runs=len(g), worst_recovery_after_release_s=max(x["recovery_after_release_s"] for x in g),
                             worst_tail_error_m=max(x["final_10s_max_abs_error"] for x in g))
        result[role]=groups
    return result


def main():
    output=ROOT/"outputs/second-order-stability-review"
    if output.exists(): raise FileExistsError("保留已有图像和审查报告")
    output.mkdir(); (output/"figures").mkdir()
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    plt.rcParams.update({"font.size":10,"axes.titleweight":"bold","axes.labelweight":"bold","figure.facecolor":"white"})
    colors=("#c57a38","#138777")
    origins={"r4":ROOT/"outputs/second-order-refinement-r4", "pd":ROOT/"outputs/second-order-pd-comparison"}
    summaries={}
    files=[]
    def save(fig,name):
        for ext in ("png","svg"):
            path=output/f"figures/{name}.{ext}"
            fig.savefig(path,dpi=170)
            destination=ROOT/f"docs/design/second-order-stability-{name}.{ext}"
            if destination.exists(): raise FileExistsError(destination)
            shutil.copyfile(path,destination)
            files.append(path.relative_to(output).as_posix())
        plt.close(fig)
    for key,root in origins.items():
        selection=read(root/"search/selection.json")
        validation=read(root/"validation/summary.json")
        recovery=read(root/"recovery/recovery-summary.json")["cases"]
        stats=recovery_stats(root)
        baseline_rate=selection["decay_policy"]["baseline_rate_per_s"]
        candidate_rate=selection["candidate"]["decay_rate_per_s"]
        summary=dict(label="R4 faster PID" if key == "r4" else "PD + nominal feedforward", parameters=selection["candidate"]["parameters"],
            decay=dict(baseline_per_s=baseline_rate,candidate_per_s=candidate_rate,ratio=candidate_rate/baseline_rate,
                       baseline_modal_efold_s=1/baseline_rate,candidate_modal_efold_s=1/candidate_rate),
            paired_validation=validation["groups"], recovery=stats,
            independent_audit_passed=read(root/"independent-audit.json")["passed"],
            independent_decay_passed=read(root/"independent-decay.json")["passed"],
            scope="finite synthetic evidence; fixed delay; modal scale is not guaranteed settling")
        summaries[key]=summary
        if key == "pd":
            all_before=sum(g["baseline"]["unsuccessful"] for g in validation["groups"].values())
            all_after=sum(g["improved"]["unsuccessful"] for g in validation["groups"].values())
            constraints=dict(fresh_not_met_no_worse=all_after <= all_before,
                sat_and_action_counts_no_worse=all(sum(g["improved"]["violations"][m] for g in validation["groups"].values()) <= sum(g["baseline"]["violations"][m] for g in validation["groups"].values()) for m in ("saturation_max","variation_max")),
                worst_pulse_recovery_no_worse=stats["candidate"]["pulse"]["worst_recovery_after_release_s"] <= stats["baseline"]["pulse"]["worst_recovery_after_release_s"],
                worst_initial_recovery_no_worse=stats["candidate"]["initial"]["worst_recovery_after_release_s"] <= stats["baseline"]["initial"]["worst_recovery_after_release_s"],
                all_tails_within_band=max(x["final_10s_max_abs_error"] for x in recovery) <= .01,
                independent_audits_passed=summary["independent_audit_passed"] and summary["independent_decay_passed"], fourfold_decay=candidate_rate >= 4*baseline_rate)
            summary["promotion"]=dict(checks=constraints,approved=all(constraints.values()),default_parameters_changed=False)
            assert not summary["promotion"]["approved"], "本轮预期保留默认；若数据变化须重新审查交付决定"
        assessed=read(root/"search/summary.json")["candidates"]
        fig,ax=plt.subplots(figsize=(10.5,5.2),layout="constrained")
        pts=ax.scatter([x["decay_rate_per_s"]/baseline_rate for x in assessed],[x["score"][1] for x in assessed],
            c=[x["score"][5] for x in assessed],cmap="viridis",s=48,alpha=.8)
        ax.scatter(candidate_rate/baseline_rate,selection["candidate"]["score"][1],marker="*",s=240,color="#d24e43",label="Frozen comparison")
        ax.scatter(1.,assessed[0]["score"][1],marker="s",s=90,color=colors[0],label="R3 baseline")
        ax.axvline(2,color="#9a9a9a",ls="--");ax.axvline(4,color="#9a9a9a",ls=":")
        ax.set(xlabel="Worst sampled modal decay / baseline",ylabel="Development cases violating any requirement",
               title=f"{summary['label']}: development tradeoff (not fresh validation)")
        ax.legend();fig.colorbar(pts,ax=ax,label="Mean input variation / (1/s)");save(fig,f"{key}-development")
        dense=read(root/"independent-decay.json")["dense_grid"]
        fig,axes=plt.subplots(1,2,figsize=(12,4.5),layout="constrained")
        vmax=max(p["decay_rate_per_s"] for g in dense for p in g["points"])
        for ax,g,label in zip(axes,dense,("R3 baseline",summary["label"])):
            arr=np.array([p["decay_rate_per_s"] for p in g["points"]]).reshape(81,16)
            im=ax.imshow(arr,origin="lower",aspect="auto",extent=(-.01,.31,.491875,1.808125),vmin=0,vmax=vmax,cmap="viridis")
            ax.set(xlabel="Fixed measurement delay / s",ylabel="Mass / kg",title=label)
        fig.suptitle("Independent denser finite grid: 81 masses x 16 fixed delays",fontweight="bold")
        fig.colorbar(im,ax=axes,label="Modal decay rate / (1/s)");save(fig,f"{key}-decay-map")
        fig,axes=plt.subplots(1,2,figsize=(12,4.8),layout="constrained")
        for ax,(family,g) in zip(axes,validation["groups"].items()):
            for role,label,color,offset in (("baseline","R3 baseline",colors[0],-.18),("improved",summary["label"],colors[1],.18)):
                values=[g[role]["unsuccessful"],*[g[role]["violations"][m] for m in ("error_max","saturation_max","variation_max")]]
                bars=ax.bar(np.arange(4)+offset,values,.36,label=label,color=color)
                ax.bar_label(bars,padding=3,fontsize=9)
            ax.set_xticks(range(4),["Any","Error","Saturation","Action"])
            ax.set(title=f"{family}: {g['baseline']['runs']} same inputs",ylabel="Cases violating frozen requirements")
            ax.set_ylim(0,max(g['baseline']['runs']*.75,30));ax.legend(fontsize=8)
        save(fig,f"{key}-validation")
        ids=sorted({x["case_id"].split("_",1)[1] for x in recovery})
        fig,ax=plt.subplots(figsize=(13,5.5),layout="constrained")
        labels=[]
        for cid,label,color,offset in ((0,"R3 baseline",colors[0],-.18),(1,summary["label"],colors[1],.18)):
            group=[next(x for x in recovery if x["case_id"]==f"c{cid}_{case}") for case in ids]
            ax.bar(np.arange(len(ids))+offset,[x["recovery_after_release_s"] for x in group],.36,color=color,label=label)
            if cid==0:labels=[f"m={x['point']['plant.mass_kg']:g}, d={x['point']['conditions.measurement_delay_s']:g}\n{('init' if x['family']=='initial_offset' else '+pulse' if x['family'].startswith('positive') else '-pulse')}" for x in group]
        ax.set_xticks(range(len(ids)),labels,rotation=30,ha="right",fontsize=8)
        ax.set(ylabel="Sustained band entry after release / s",title="All 12 paired nonlinear recovery cases; 0.01 m band, 120 s record")
        ax.legend();save(fig,f"{key}-recovery-all")
        records=read(root/"recovery/results.json")
        fig,axes=plt.subplots(2,2,figsize=(12,7),layout="constrained")
        for col,mass in enumerate((.5,1.8)):
            for cid,label,color in ((0,"R3 baseline",colors[0]),(1,summary["label"],colors[1])):
                r=next(x for x in records if x["candidate_id"]==cid and x["family"]=="positive_saturation_pulse" and x["point"]=={"plant.mass_kg":mass,"conditions.measurement_delay_s":.3})
                rows=traces(root/"recovery",r);t=[x["time_s"] for x in rows]
                axes[0,col].plot(t,[x["output"] for x in rows],color=color,label=label)
                axes[1,col].semilogy(t,[max(1e-9,abs(x["reference"]-x["output"])) for x in rows],color=color,label=label)
            axes[0,col].axhline(.5,color="#999",ls=":");axes[0,col].set(xlim=(0,25),ylabel="Output / m",title=f"Mass {mass:g} kg, fixed delay .30 s")
            axes[1,col].axhline(.01,color="#999",ls="--",label="0.01 m band")
            axes[1,col].set(xlim=(0,120),ylim=(1e-9,10),xlabel="Time / s",ylabel="Absolute tracking error / m");axes[0,col].legend(fontsize=8)
        fig.suptitle("Beyond-domain +10 N pulse: full tail is retained",fontweight="bold");save(fig,f"{key}-long-tail")
        fig,axes=plt.subplots(1,2,figsize=(12,4.5),layout="constrained")
        for ax,mass in zip(axes,(.5,1.8)):
            for cid,label,color in ((0,"R3 baseline",colors[0]),(1,summary["label"],colors[1])):
                r=next(x for x in records if x["candidate_id"]==cid and x["family"]=="positive_saturation_pulse" and x["point"]=={"plant.mass_kg":mass,"conditions.measurement_delay_s":.3})
                rows=[x for x in traces(root/"recovery",r) if x["interval_s"]>0]
                ax.plot([x["time_s"] for x in rows],[x["applied_input"] for x in rows],color=color,label=label)
                ax.plot([x["time_s"] for x in rows],[x["requested_input"] for x in rows],color=color,ls=":",alpha=.65)
            ax.axhline(5,color="#999",ls="--");ax.axhline(-5,color="#999",ls="--")
            ax.set(xlim=(0,12),xlabel="Time / s",ylabel="Input / N",title=f"m={mass:g}kg, delay=.30s; dotted=requested");ax.legend(fontsize=8)
        save(fig,f"{key}-saturation-actions")
    diagnostic_root=origins["pd"]/"diagnostics"
    diagnostic=read(diagnostic_root/"summary.json")["cases"]
    fig,ax=plt.subplots(figsize=(12,5.5),layout="constrained")
    ids=sorted({x["case_id"].split("_",1)[1] for x in diagnostic})
    for cid,label,color,offset in ((0,"R3 baseline",colors[0],-.18),(1,"PD + nominal feedforward",colors[1],.18)):
        group=[next(x for x in diagnostic if x["case_id"]==f"c{cid}_{case}") for case in ids]
        ax.bar(np.arange(len(ids))+offset,[x["final_10s_mean_abs_error"] for x in group],.36,color=color,label=label)
        if cid==0:labels=[x["family"].replace("constant_load_","load ").replace("stiffness_","k ")+f"\nd={x['point']['conditions.measurement_delay_s']:g}s" for x in group]
    ax.set_xticks(range(len(ids)),labels,rotation=20,ha="right",fontsize=9)
    ax.axhline(.01,color="#777",ls="--",label="0.01 m reference band")
    ax.set(ylabel="Mean absolute error over final 10 s / m",title="Scope diagnostic: persistent loads and stiffness mismatch (not original domain)")
    ax.legend();save(fig,"pd-applicability-limits")
    summaries["pd"]["applicability_diagnostics"]=diagnostic
    negatives={}
    for round_ in (5,6):
        r=ROOT/f"outputs/second-order-refinement-r{round_}"
        negatives[f"r{round_}"]=dict(outcome=read(r/"search/summary.json")["outcome"], audit=read(r/"rejected-audit.json"))
    summary=dict(schema="stability-review-1.1",rounds=summaries,rejected_searches=negatives,
        new_closed_loop_runs=5392, reused_development_runs=1056, figures_png=len(files)//2,
        default_parameters_changed=False, source_hashes={str(p.relative_to(ROOT)):sha(p) for r in origins.values() for p in (r/"search/selection.json",r/"validation/checksums.json",r/"recovery/checksums.json",r/"independent-audit.json",r/"independent-decay.json")},
        scientific_scope="synthetic finite model evidence; no hardware/global/continuous-domain/time-varying-delay guarantee; independent replays are not new closed-loop experiments")
    atomic_json(output/"summary.json",summary)
    gallery="".join(f'<figure><a href="{p[:-3]}svg"><img src="{p}" loading="lazy"></a><figcaption>{Path(p).stem}</figcaption></figure>' for p in files if p.endswith(".png"))
    links=[]
    for key,r in origins.items():
        for section in ("search","validation","recovery"):
            links.append(f'<a href="../{r.name}/{section}/report.html">{key} · {section} · 原始轨迹</a>')
    (output/"report.html").write_text('''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>二阶稳定性专项验收</title>
<style>body{max-width:1300px;margin:auto;padding:32px;background:#11151b;color:#e7ecf1;font:16px/1.8 sans-serif}h1,h2,strong{font-weight:750}a{color:#a7d45b}img{width:100%;border-radius:8px;background:white}figure{margin:30px 0}pre{white-space:pre-wrap;font-size:13px;background:#1b222c;padding:20px}nav{display:flex;gap:18px;flex-wrap:wrap}</style>
<h1>二阶任务 · 稳定性、长时恢复与性能折中</h1>
<p><strong>结论：保留第三轮常用参数。PD + 名义前馈确实加快自由衰减和长时恢复，但未通过新工况达标数量不退步的替换验收。</strong></p>
<p>PD 比较候选：有限网格最坏模态衰减约 9.17 倍；脉冲最坏恢复 58.12→18.10 s，初值最坏恢复 39.12→14.38 s；新域内超标 62/128→65/128，边界均 25/32。均为配对合成测试。持续负载和刚度偏差下存在静差，不能作为通用 PID 替代。</p>
<p>第四轮的极点改善伴随最坏饱和恢复退步（58.12→67.28 s）；第五/六轮均未通过事先开发筛选。比较候选重用了第六轮开发数据，开发标准改变已公开，未伪装成新实验或第六轮成功。</p>
<nav>'''+" · ".join(links)+'''</nav><p><a href="summary.json">机器可读结论和来源</a> · 图片点击可打开 SVG。所有旧资料保留。</p>'''+gallery+'<h2>完整数值与适用范围</h2><pre>'+html.escape(json.dumps(summary,ensure_ascii=False,indent=2))+'</pre></html>',encoding="utf8")
    atomic_json(output/"checksums.json",{p.relative_to(output).as_posix():sha(p) for p in sorted(output.rglob("*")) if p.is_file() and p.name!="checksums.json"})
    print("REPORT",output/"report.html", "PNG/SVG pairs",len(files)//2)


if __name__ == "__main__": main()
