"""Preserve literature-driven PID results, ablations and the failed first round."""
import csv
import json
import math
from pathlib import Path
import shutil
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from controlstresslab.experiment import atomic_json,sha
from controlstresslab.frequency_model import response


def read(path):return json.loads(path.read_text(encoding="utf8"))


def trace(folder,r):
    with (folder/r["trace_file"]).open(encoding="utf8",newline="") as f:
        return [{k:(float(v) if v and k not in ("action_taken","transition_completed") else v) for k,v in row.items()} for row in csv.DictReader(f)]


def main():
    output=ROOT/"outputs/pid-papers-review"
    if output.exists():raise FileExistsError("保留已有图表")
    output.mkdir();(output/"figures").mkdir()
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    plt.rcParams.update({"font.size":10,"axes.titleweight":"bold","axes.labelweight":"bold"})
    colors=("#c47a35","#168775");figures=[];rounds={}
    def save(fig,name):
        for ext in ("png","svg"):
            path=output/f"figures/{name}.{ext}";fig.savefig(path,dpi=170)
            destination=ROOT/f"docs/design/pid-papers-{name}.{ext}"
            if destination.exists():raise FileExistsError(destination)
            shutil.copyfile(path,destination)
        figures.append(name);plt.close(fig)
    for number in (1,2):
        root=ROOT/f"outputs/pid-papers-refinement-r{number}"
        selection=read(root/"search/selection.json");development=read(root/"search/summary.json")["candidates"]
        validation=read(root/"validation/summary.json")["groups"]
        recovery=read(root/"recovery/recovery-summary.json")["cases"]
        records=read(root/"recovery/results.json");diagnostics=read(root/"diagnostics/summary.json")["cases"]
        audit=read(root/"independent-model-audit.json");models=read(root/"linear-models.json")["entries"]
        def worst(cid,family):return max(x["recovery_after_release_s"] for x in recovery if x["candidate_id"]==cid and ("pulse" in x["family"] if family=="pulse" else x["family"]=="initial_offset"))
        rounds[f"r{number}"]=dict(candidate=selection["candidate"],selection_sha256=sha(root/"search/selection.json"),
            paired_validation=validation,decay_ratio=audit["decay_ratio"],decay_rate_per_s=audit["decay_rate_per_s"],
            worst_recovery={role:{family:worst(cid,family) for family in ("pulse","initial")} for cid,role in ((0,"baseline"),(1,"candidate"))},
            worst_scope_tail={role:max(x["final_10s_max_abs_error"] for x in diagnostics if x["candidate_id"]==cid) for cid,role in ((0,"baseline"),(1,"candidate"))},
            independent_passed=audit["passed"] and read(root/"independent-audit.json")["passed"],
            outcome="not_promoted_initial_recovery_regression" if number==1 else "approved_by_declared_gates")
        prefix=f"r{number}"
        fig,axes=plt.subplots(1,2,figsize=(12,4.8),layout="constrained")
        for ax,(family,g) in zip(axes,validation.items()):
            for role,label,color,offset in (("baseline","R3 baseline",colors[0],-.18),("improved","Paper PID",colors[1],.18)):
                values=[g[role]["unsuccessful"],*[g[role]["violations"][m] for m in ("error_max","saturation_max","variation_max")]]
                bars=ax.bar(np.arange(4)+offset,values,.36,label=label,color=color);ax.bar_label(bars,padding=3)
            ax.set_xticks(range(4),["Any","Error","Saturation","Action"]);ax.set_ylim(0,max(32,g['baseline']['runs']*.75))
            ax.set(title=f"{family}: {g['baseline']['runs']} paired inputs",ylabel="Cases violating unchanged requirements");ax.legend(fontsize=8)
        fig.suptitle(f"Round {number}: frozen fresh-input comparison (distinct seeds per round)",fontweight="bold");save(fig,prefix+"-validation")
        ids=sorted({x["case_id"].split("_",1)[1] for x in recovery})
        fig,ax=plt.subplots(figsize=(13,5.5),layout="constrained")
        for cid,label,color,offset in ((0,"R3 baseline",colors[0],-.18),(1,"Paper PID",colors[1],.18)):
            group=[next(x for x in recovery if x["case_id"]==f"c{cid}_{case}") for case in ids]
            ax.bar(np.arange(12)+offset,[x["recovery_after_release_s"] for x in group],.36,label=label,color=color)
            if cid==0:labels=[f"m={x['point']['plant.mass_kg']:g}, d={x['point']['conditions.measurement_delay_s']:g}\n"+("init" if x["family"]=="initial_offset" else "+pulse" if x["family"].startswith("positive") else "-pulse") for x in group]
        ax.set_xticks(range(12),labels,rotation=25,ha="right",fontsize=8);ax.set(ylabel="Sustained band entry after release / s",title=f"Round {number}: all previously observed 120 s regression cases, band 0.01 m")
        ax.legend();save(fig,prefix+"-recovery-all")
        fig,axes=plt.subplots(2,2,figsize=(12,7),layout="constrained")
        for col,mass in enumerate((.5,1.8)):
            for cid,label,color in ((0,"R3 baseline",colors[0]),(1,"Paper PID",colors[1])):
                record=next(x for x in records if x["candidate_id"]==cid and x["family"]=="positive_saturation_pulse" and x["point"]=={"plant.mass_kg":mass,"conditions.measurement_delay_s":.3})
                rows=trace(root/"recovery",record);t=[x["time_s"] for x in rows]
                axes[0,col].plot(t,[x["output"] for x in rows],color=color,label=label)
                axes[1,col].semilogy(t,[max(1e-8,abs(x["reference"]-x["output"])) for x in rows],color=color)
            axes[0,col].axhline(.5,color="#999",ls=":");axes[0,col].set(xlim=(0,25),ylabel="Output / m",title=f"Mass {mass:g}kg, delay .30s");axes[0,col].legend(fontsize=8)
            axes[1,col].axhline(.01,color="#999",ls="--");axes[1,col].set(xlim=(0,120),ylim=(1e-8,10),xlabel="Time / s",ylabel="Absolute tracking error / m")
        fig.suptitle(f"Round {number}: +10 N saturation pulse, full tail retained",fontweight="bold");save(fig,prefix+"-long-tail")
        fig,axes=plt.subplots(1,2,figsize=(12,4.7),layout="constrained")
        for ax,mass in zip(axes,(.5,1.8)):
            for cid,label,color in ((0,"R3 baseline",colors[0]),(1,"Paper PID",colors[1])):
                r=next(x for x in records if x["candidate_id"]==cid and x["family"]=="positive_saturation_pulse" and x["point"]=={"plant.mass_kg":mass,"conditions.measurement_delay_s":.3})
                rows=[x for x in trace(root/"recovery",r) if x["interval_s"]>0]
                ax.plot([x["time_s"] for x in rows],[x["applied_input"] for x in rows],label=label,color=color)
                ax.plot([x["time_s"] for x in rows],[x["requested_input"] for x in rows],ls=":",color=color,alpha=.8)
            ax.axhline(5,color="#777",ls="--");ax.axhline(-5,color="#777",ls="--")
            ax.set(xlim=(0,1.7),xlabel="Time / s",ylabel="Input / N",title=f"m={mass:g}kg: dotted=requested, solid=applied");ax.legend(fontsize=8)
        fig.suptitle("Reference derivative shaping includes a real clipped kick; it is not hidden",fontweight="bold");save(fig,prefix+"-reference-kick")
        chosen_feedback=selection["candidate"]["source_feedback_id"]
        group=[x for x in development[1:] if x["source_feedback_id"]==chosen_feedback]
        pulse_summary=read(root/"pulse-development/summary.json")["cases"] if (root/"pulse-development/summary.json").exists() else None
        fig,axes=plt.subplots(1,2,figsize=(12,4.6),layout="constrained")
        for tt,marker in ((0.,"o"),(.3,"s"),(1.,"^")):
            g=sorted((x for x in group if x["parameters"]["anti_windup_tracking_s"]==tt),key=lambda x:x["parameters"]["derivative_reference_weight"])
            label="Conditional I" if not tt else f"Tracking Tt={tt:g}s"
            axes[0].plot([x["parameters"]["derivative_reference_weight"] for x in g],[x["score"][4] for x in g],marker=marker,label=label)
            values=[max(v["recovery_after_release_s"] for v in pulse_summary if v["candidate_id"]==x["candidate_id"]) for x in g] if pulse_summary else [x["score"][1] for x in g]
            axes[1].plot([x["parameters"]["derivative_reference_weight"] for x in g],values,marker=marker,label=label)
        axes[0].set(xlabel="Reference derivative weight c",ylabel="Mean development NRMSE")
        axes[1].set(xlabel="Reference derivative weight c",ylabel="Worst pulse recovery / s" if pulse_summary else "Development cases violating requirements")
        for ax in axes:ax.legend(fontsize=8)
        fig.suptitle(f"Same feedback {chosen_feedback}: component ablation, observed development inputs",fontweight="bold");save(fig,prefix+"-ablations")
        omega=np.geomspace(.02,.95*np.pi/.02,600);fig,axes=plt.subplots(1,2,figsize=(12,4.5),layout="constrained")
        freq_save={}
        for role,label,color in (("baseline","R3 baseline",colors[0]),("candidate","Paper PID",colors[1])):
            model=next(x["model"] for x in models if x["role"]==role and x["mass_kg"]==1.15 and x["delay_s"]==.3)
            values=response(model,omega)
            axes[0].semilogx(omega,20*np.log10(abs(values["Y_R"])),label=label,color=color)
            axes[1].semilogx(omega,20*np.log10(abs(values["U_N"])),label=label,color=color)
            freq_save[role]={key:[dict(real=float(z.real),imag=float(z.imag)) for z in values[key]] for key in ("Y_R","U_N")}
        for ax,ylabel in zip(axes,("Reference to output / dB","Measurement noise to action / dB")):
            ax.set(xlabel="Angular frequency / rad/s",ylabel=ylabel);ax.legend(fontsize=8)
        fig.suptitle("Fixed 1.15 kg / .30 s linear model: reference and noise are separate channels",fontweight="bold");save(fig,prefix+"-channels")
        atomic_json(output/f"{prefix}-frequency-data.json",dict(omega_rad_s=omega.tolist(),channels=freq_save))
        ids=sorted({x["case_id"].split("_",1)[1] for x in diagnostics});fig,ax=plt.subplots(figsize=(12,5.2),layout="constrained")
        for cid,label,color,offset in ((0,"R3 baseline",colors[0],-.18),(1,"Paper PID",colors[1],.18)):
            g=[next(x for x in diagnostics if x["case_id"]==f"c{cid}_{case}") for case in ids]
            ax.bar(np.arange(8)+offset,[x["final_10s_max_abs_error"] for x in g],.36,label=label,color=color)
            if cid==0:labels=[x["family"].replace("constant_load_","load ").replace("stiffness_","k ")+f"\nd={x['point']['conditions.measurement_delay_s']:g}s" for x in g]
        ax.axhline(.01,color="#888",ls="--");ax.set_yscale("log");ax.set_ylim(1e-8,.02)
        ax.set_xticks(range(8),labels,rotation=20,ha="right",fontsize=8);ax.set(ylabel="Final 10 s maximum absolute error / m",title="Integral retained: persistent loads and stiffness mismatch (scope regression)");ax.legend()
        save(fig,prefix+"-persistent-load")
        fig,axes=plt.subplots(1,2,figsize=(12,4.4),layout="constrained");arrays=[]
        for role in ("baseline","candidate"):
            g=[x for x in models if x["role"]==role]
            arrays.append(np.array([-math.log(x["noise"]["spectral_radius"])/.02 for x in g]).reshape(5,16))
        for ax,data,label in zip(axes,arrays,("R3 baseline","Paper PID")):
            im=ax.imshow(data,origin="lower",aspect="auto",extent=(-.01,.31,.3375,1.9625),vmin=0,vmax=max(float(np.max(x)) for x in arrays),cmap="viridis")
            ax.set(xlabel="Fixed measurement delay / s",ylabel="Mass / kg",title=label);ax.set_yticks([.5,.825,1.15,1.475,1.8])
        fig.colorbar(im,ax=axes,label="Modal decay rate / (1/s)");fig.suptitle("Finite 5 x 16 grid; no continuous-domain or switching guarantee",fontweight="bold");save(fig,prefix+"-decay-grid")
        for path in (root/"validation/figures").glob("*"):
            if path.suffix in (".png",".svg"):
                dest=ROOT/f"docs/design/pid-papers-raw-r{number}-validation-{path.name}"
                if dest.exists():raise FileExistsError(dest)
                shutil.copyfile(path,dest)
    final=rounds["r2"];fig,axes=plt.subplots(1,3,figsize=(13,4.6),layout="constrained")
    g=final["paired_validation"]["fresh_domain"]
    axes[0].bar([0,1],[g["baseline"]["unsuccessful"],g["improved"]["unsuccessful"]],color=colors)
    for i,v in enumerate((g["baseline"]["unsuccessful"],g["improved"]["unsuccessful"])):axes[0].text(i,v+.6,str(v),ha="center",fontweight="bold")
    axes[0].set(ylim=(0,75),ylabel="Violating cases / 128",title="Fresh paired domain inputs")
    for role,label,color,offset in (("baseline","R3 baseline",colors[0],-.18),("candidate","Paper PID",colors[1],.18)):
        values=[final["worst_recovery"][role][key] for key in ("pulse","initial")]
        bars=axes[1].bar(np.arange(2)+offset,values,.36,label=label,color=color);axes[1].bar_label(bars,padding=3,fmt="%.2f")
    axes[1].set_xticks([0,1],["Pulse","Initial state"]);axes[1].set(ylim=(0,70),ylabel="Worst recovery / s",title="120 s regression; 0.01 m band");axes[1].legend(fontsize=8)
    taus=[1/final["decay_rate_per_s"][key] for key in ("baseline","candidate")]
    bars=axes[2].bar([0,1],taus,color=colors);axes[2].bar_label(bars,padding=3,fmt="%.2f")
    axes[2].set(ylim=(0,44),ylabel="Slowest modal e-fold / s",title="Finite-grid linear modal scale")
    for ax in (axes[0],axes[2]):ax.set_xticks([0,1],["R3 baseline","Paper PID"])
    fig.suptitle("Literature-guided PID: modest tracking gain, faster worst recovery, integral retained",fontweight="bold");save(fig,"final-overview")
    summary=dict(rounds=rounds,promotion=read(ROOT/"outputs/pid-papers-refinement-r2/promotion.json"),new_closed_loop_runs=3852,
        generated_figure_pairs=len(figures),preserved_raw_validation_pairs=12,full_tests=254,gui_targeted_tests=22,
        skill_receipt_sha256=sha(ROOT/"outputs/pid-literature-research-2026-11-01/skill-final-receipt.json"),
        scope="finite synthetic evidence; not hardware data, zero failures or global robust stability; distinct fresh seeds per round; recovery inputs are known regression cases")
    atomic_json(output/"summary.json",summary)
    gallery="".join(f'<figure><a href="figures/{name}.svg"><img src="figures/{name}.png" loading="lazy"></a><figcaption>{name}</figcaption></figure>' for name in ["final-overview",*figures[:-1]])
    (output/"report.html").write_text('''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>文献PID改进验收</title>
<style>body{max-width:1300px;margin:auto;padding:32px;background:#11151b;color:#e8edf1;font:16px/1.8 sans-serif}h1,h2,strong{font-weight:750}a{color:#a7d45b}img{width:100%;background:white;border-radius:8px}figure{margin:30px 0}pre{white-space:pre-wrap;font-size:13px;background:#1d2631;padding:20px}</style>
<h1>文献驱动PID改进 · v1.1.2</h1><p><strong>第二轮通过事先替换条件：保留积分，采用参考微分加权的双自由度PID与原条件积分；回算结构已实现并参与对照，本轮未胜出。</strong></p>
<p>同一批新域内输入：越限57/128→55/128，平均NRMSE .25932→.25295；边界仍25/32；饱和/动作超标均0。最坏脉冲恢复58.12→36.86s，最坏初值恢复39.12→29.80s；有限网格最慢模态衰减约2.85倍。部分逐工况恢复仍退步，参考阶跃出现真实短时限幅，图中完整展示。</p>
<p>第一轮虽减少短窗口误差，却使最坏初值恢复退步，未推荐；第二轮把已见长时工况纳入开发，再换全新种子冻结验证。两轮3852次仿真，恢复/适用边界是已见输入回归，不伪装成未见泛化。全部为合成模型，无硬件或全域稳定性保证。</p>
<p>方法来源：<a href="https://skoge.folk.ntnu.no/puublications_others/2003-araki-2dof-control.pdf">双自由度PID</a> · <a href="https://lup.lub.lu.se/search/files/11244316/rund90t.pdf">抗积分饱和</a> · <a href="https://skoge.folk.ntnu.no/prost/proceedings/ifac2014/media/files/1486.pdf">闭环噪声指标</a>。结构已有文献，不声称原创理论。</p>
<p><a href="../pid-papers-refinement-r1/validation/report.html">第一轮新验证与CSV</a> · <a href="../pid-papers-refinement-r2/validation/report.html">第二轮新验证与CSV</a> · <a href="../pid-papers-refinement-r2/promotion.json">冻结验收决定</a> · <a href="summary.json">完整数值</a></p>'''+gallery+'</html>',encoding="utf8")
    atomic_json(output/"checksums.json",{p.relative_to(output).as_posix():sha(p) for p in sorted(output.rglob("*")) if p.is_file() and p.name!="checksums.json"})
    print("REPORT",output/"report.html",len(figures),"new PNG/SVG pairs, plus 12 raw validation pairs")


if __name__=="__main__":main()
