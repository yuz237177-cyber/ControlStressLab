"""Save residual/robustness plots and the two rejected study outcomes."""
from pathlib import Path
import csv
import hashlib
import html
import json
import shutil
import sys
from copy import deepcopy

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from controlstresslab.experiment import atomic_json,read_trace,sha
from controlstresslab.frequency_model import compile_model,response

def read(path):return json.loads(Path(path).read_text(encoding="utf8"))

def main():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    r1=ROOT/"outputs/pid-robust-refinement-r1";r2=ROOT/"outputs/pid-robust-refinement-r2"
    out=ROOT/"outputs/pid-robust-review"
    if out.exists():raise FileExistsError("Preserve prior report and figures")
    out.mkdir();(out/"figures").mkdir()
    plt.rcParams.update({"font.size":11,"axes.titleweight":"bold","axes.labelweight":"bold"})
    colors=("#647b92","#188675");figures=[]
    def save(fig,name):
        for ax in fig.axes:ax.grid(alpha=.15)
        for ext in ("png","svg"):
            p=out/f"figures/{name}.{ext}";fig.savefig(p,dpi=170)
            target=ROOT/f"docs/design/pid-robust-{name}.{ext}"
            if target.exists():raise FileExistsError(target)
            shutil.copyfile(p,target)
        figures.append(name);plt.close(fig)
    diagnosis=read(r1/"residual-diagnosis.json");s=read(r1/"search/selection.json")
    base=read(r1/"baseline-robustness.json");candidate=read(r1/f"finalist-{s['candidate']['candidate_id']}-profile.json")
    validation=read(r1/"validation/summary.json")["groups"]
    counter=read(r1/"counterfactuals/results.json");recovery=read(r1/"recovery-final/summary.json")["cases"]
    audits=[read(p/"independent-audit.json") for p in (r1,r2)]
    assert all(x["passed"] for x in audits)
    cf={f:dict(mean_nrmse=float(np.mean([r["metrics"]["normalized_rmse"] for r in counter if r["family"]==f])),
                violations=sum(bool(r["issues"]) for r in counter if r["family"]==f)) for f in ("original","noise_off","pulse_off","both_off")}
    # Recompute the frozen rejection gate from paired fresh results.
    checks={}
    for metric in ("error_max","saturation_max","variation_max"):
        checks[metric]=sum(g["improved"]["violations"][metric] for g in validation.values())<=sum(g["baseline"]["violations"][metric] for g in validation.values())
    checks["mean_domain_error"]=validation["fresh_domain"]["improved"]["mean"]["normalized_rmse"]<=validation["fresh_domain"]["baseline"]["mean"]["normalized_rmse"]
    checks["independent_audit"]=audits[0]["passed"]
    # Independently re-evaluate the second round's development gates.
    dev=read(r2/"search/results.json");devrows=[]
    for cid in range(28):
        row=dict(candidate_id=cid)
        for family in ("fresh_domain","boundary"):
            group=[r for r in dev if r["candidate_id"]==cid and r["family"]==family]
            row[family]=dict(violations=sum(bool(r["issues"]) for r in group),mean_nrmse=float(np.mean([r["metrics"]["normalized_rmse"] for r in group])))
        devrows.append(row)
    feasible=[x for x in devrows[1:] if x["fresh_domain"]["violations"]<=devrows[0]["fresh_domain"]["violations"] and x["fresh_domain"]["mean_nrmse"]<=devrows[0]["fresh_domain"]["mean_nrmse"] and x["boundary"]["violations"]<=devrows[0]["boundary"]["violations"]]
    assert not feasible and read(r2/"short-decision.json")["eligible_ids"]==[]
    decision=dict(approved=all(checks.values()),checks=checks,selection_sha256=sha(r1/"search/selection.json"),
        reason="fresh error violations and mean error regress; retain current recommended preset")
    assert not decision["approved"]
    atomic_json(r1/"decision.json",decision)
    summary=dict(date="2026-11-02",outcome="no_replacement",diagnosis=diagnosis,counterfactuals=cf,
        baseline_envelope=base["worst"],candidate_envelope=candidate["worst"],r1_validation=validation,
        r1_decision=decision,r2_development=devrows,r2_validation_started=False,
        independent_passed=True,total_new_research_runs=sum(x["total_new_research_runs"] for x in audits),
        incomplete_zero_run_attempt="r1/recovery contains a preserved zero-run metadata failure; completed paired recovery is recovery-final",
        rendering_recovery="r2 plotting failure recovered from existing 2240 raw records; no simulations or selection repeated",
        scope="finite synthetic diagnosis and numerical robustness observations; no hardware, global robustness or population-risk claim")
    atomic_json(out/"summary.json",summary)
    fig,axes=plt.subplots(1,2,figsize=(12,4.8),layout="constrained")
    phases=("before_pulse","during_pulse","after_pulse")
    axes[0].bar(["Before pulse","During pulse","After pulse"],[diagnosis["failure_windows"][k] for k in phases],color=["#6d84a1","#c99544","#288b79"])
    axes[0].set(ylabel="Cases (of 80 failures)",title="Window with largest squared-error contribution")
    axes[1].bar(["Before pulse","During pulse","After pulse"],[diagnosis["failure_sse"][k] for k in phases],color=colors[0])
    axes[1].set(ylabel="Summed integral squared error / m² s",title="Descriptive accounting, not causal attribution")
    save(fig,"residual-windows")
    fig,ax=plt.subplots(figsize=(10,5.2),layout="constrained")
    tags=list(cf)
    for i in range(16):
        y=[counter[i*4+j]["metrics"]["normalized_rmse"] for j in range(4)]
        ax.plot(range(4),y,c="#6d84a1",alpha=.3,marker="o",ms=3)
    ax.plot(range(4),[cf[t]["mean_nrmse"] for t in tags],c=colors[1],lw=3,marker="D",label="Mean of selected 16 cases")
    ax.axhline(.25,c="#c55743",ls="--",label="Original requirement")
    ax.set(xticks=range(4),xticklabels=["Original","Noise off","Pulse off","Both off"],ylabel="Normalized RMSE",title="Paired counterfactuals | observed diagnostic inputs")
    ax.legend();save(fig,"counterfactuals")
    fig,ax=plt.subplots(figsize=(10,5.2),layout="constrained")
    for failed,label,color in ((False,"Met",colors[1]),(True,"Error exceeded", "#c76c44")):
        rows=[r for r in diagnosis["cases"] if r["failed"]==failed]
        ax.scatter([r["point"]["conditions.measurement_delay_s"] for r in rows],[r["point"]["plant.mass_kg"] for r in rows],
            s=[25+35*abs(r["point"]["disturbance.amplitude"]) for r in rows],alpha=.65,color=color,label=label)
    ax.set(xlabel="Fixed measurement delay / s",ylabel="Mass / kg",title="All 160 observed cases | marker area reflects pulse amplitude")
    ax.legend();save(fig,"failure-map")
    fig,axes=plt.subplots(2,2,figsize=(12,8),layout="constrained")
    for j,(report,label) in enumerate(((base,"Current recommendation"),(candidate,"Rejected robust candidate"))):
        for i,key in enumerate(("Ms","Mt")):
            data=np.array([[next(r[key] for r in report["points"] if r["mass_kg"]==mass and abs(r["delay_s"]-delay*.02)<1e-10) for delay in range(16)] for mass in (.5,.825,1.15,1.475,1.8)])
            image=axes[i,j].imshow(data,origin="lower",aspect="auto",extent=(0,.3,.5,1.8),vmin=1,vmax=base["worst"][key],cmap="magma")
            axes[i,j].set(xlabel="Fixed measurement delay / s",ylabel="Mass / kg",title=f"{label} | {key}");fig.colorbar(image,ax=axes[i,j])
    save(fig,"sensitivity-maps")
    fig,axes=plt.subplots(1,3,figsize=(14,4.8),layout="constrained")
    worst=max(base["points"],key=lambda x:x["Ms"]);w=np.geomspace(.005,150,2000)
    for p,label,color in ((s["baseline"]["parameters"],"Current",colors[0]),(s["candidate"]["parameters"],"Rejected",colors[1])):
        c=deepcopy(s["active"]["base"]);c["plant"]["mass_kg"]=worst["mass_kg"];c["conditions"]["measurement_delay_s"]=worst["delay_s"];c["controllers"][1]["parameters"]=p
        h=response(compile_model(c,"PID_aw"),w)
        for ax,key in zip(axes,("S","T","Y_D")):ax.loglog(w,abs(h[key]),label=label,c=color);ax.set(xlabel="Frequency / rad s⁻¹",ylabel=f"|{key}|",title=f"Same mass={worst['mass_kg']} kg, delay={worst['delay_s']} s")
    axes[0].legend();save(fig,"frequency-channels")
    fig,axes=plt.subplots(1,3,figsize=(14,4.8),layout="constrained")
    for ax,key,title in zip(axes,("count","normalized_rmse","input_variation_rate"),("Error violations / 128","Mean NRMSE","Mean input variation / s⁻¹")):
        g=validation["fresh_domain"]
        vals=[g[role]["violations"]["error_max"] if key=="count" else g[role]["mean"][key] for role in ("baseline","improved")]
        ax.bar(["Current","Rejected"],vals,color=colors);ax.set(title=title)
        for i,v in enumerate(vals):ax.text(i,v,f"{v:.3f}" if key!="count" else str(v),ha="center",va="bottom")
    save(fig,"fresh-validation")
    fig,ax=plt.subplots(figsize=(14,5.5),layout="constrained")
    groups=[r for r in recovery if r["candidate_id"]==0]
    for cid,label,color,offset in ((0,"Current",colors[0],-.18),(1,"Rejected",colors[1],.18)):
        vals=[r["recovery_after_release_s"] for r in recovery if r["candidate_id"]==cid]
        ax.bar(np.arange(12)+offset,vals,width=.36,label=label,color=color)
    ax.set(xticks=range(12),xticklabels=[f"m={r['point']['plant.mass_kg']}, d={r['point']['conditions.measurement_delay_s']}\n"+("initial" if r["family"]=="initial_offset" else "+10 pulse" if r["family"].startswith("positive") else "-10 pulse") for r in groups],ylabel="Recovery after release / s",title="Observed long-regression inputs | all 12 cases retained")
    ax.tick_params(axis="x",labelsize=8);ax.legend();save(fig,"all-recovery")
    fig,ax=plt.subplots(figsize=(10,5.5),layout="constrained")
    ax.scatter([x["fresh_domain"]["mean_nrmse"] for x in devrows[1:]],[x["fresh_domain"]["violations"] for x in devrows[1:]],s=55,c=colors[0],label="27 robust feedback candidates")
    b=devrows[0]["fresh_domain"];ax.scatter([b["mean_nrmse"]],[b["violations"]],s=200,marker="*",c="#c76c44",label="Current baseline")
    ax.axvline(b["mean_nrmse"],ls="--",c="#c76c44");ax.axhline(b["violations"],ls="--",c="#c76c44")
    ax.set(xlabel="Mean domain NRMSE (64 observed inputs)",ylabel="Domain error violations / 64",title="Follow-up: no candidate satisfies both error gates");ax.legend();save(fig,"balanced-development")
    records=read(r1/"validation/results.json");before={r["stimulus_sha256"]:r for r in records if r["candidate_id"]==0}
    regressions=[r for r in records if r["candidate_id"]==1 and r["issues"] and not before[r["stimulus_sha256"]]["issues"]]
    r=max(regressions,key=lambda x:x["metrics"]["normalized_rmse"]-before[x["stimulus_sha256"]]["metrics"]["normalized_rmse"])
    fig,axes=plt.subplots(3,1,figsize=(12,8),sharex=True,layout="constrained")
    for rec,label,color in ((before[r["stimulus_sha256"]],"Current",colors[0]),(r,"Rejected",colors[1])):
        rows=read_trace(r1/"validation",rec);t=[x["time_s"] for x in rows]
        axes[0].plot(t,[x["output"] for x in rows],label=label,c=color)
        axes[1].plot(t,[x["reference"]-x["output"] for x in rows],c=color)
        rows=[x for x in rows if x["applied_input"] is not None];axes[2].plot([x["time_s"] for x in rows],[x["applied_input"] for x in rows],c=color)
    axes[0].axhline(.5,ls="--",c="#c76c44");axes[0].set(title="Largest newly regressed case | identical inputs/noise/delay",ylabel="Output / m");axes[0].legend()
    axes[1].set(ylabel="Error / m");axes[2].set(ylabel="Applied input / N",xlabel="Time / s");save(fig,"regressed-trajectory")
    fig,ax=plt.subplots(figsize=(11,5.2),layout="constrained")
    keys=("Ms","Mt","decay_rate_per_s","noise_variation_per_s")
    ratios=[candidate["worst"][k]/base["worst"][k] for k in keys]
    ax.bar(range(4),ratios,color=colors[1]);ax.axhline(1,c=colors[0],ls="--");ax.set(xticks=range(4),xticklabels=["Ms (lower)","Mt (lower)","Decay (higher)","Noise action (lower)"],ylabel="Candidate / current",title="Strong linear improvements did not pass fresh error checks")
    for i,v in enumerate(ratios):ax.text(i,v,f"{v:.3f}",ha="center",va="bottom")
    save(fig,"linear-tradeoffs")
    # Preserve every generic search/validation figure, including the negative study.
    for round_id,root in ((1,r1),(2,r2)):
        for stage in ("search","validation"):
            for p in sorted((root/stage/"figures").glob("*")):
                target=ROOT/f"docs/design/pid-robust-raw-r{round_id}-{stage}-{p.name}"
                if target.exists():raise FileExistsError(target)
                shutil.copyfile(p,target)
    images="".join(f'<a href="figures/{name}.svg"><img src="figures/{name}.png"></a>' for name in figures)
    (out/"report.html").write_text('<!doctype html><meta charset="utf-8"><title>PID residual and robustness study</title><style>body{font:17px sans-serif;max-width:1350px;margin:30px auto;padding:20px;line-height:1.6}img{max-width:100%}pre{white-space:pre-wrap}</style><h1>PID剩余误差与鲁棒约束整定</h1><p>两轮均未达到替换要求，继续使用v1.1.2推荐参数。图中Rejected为第一轮冻结候选。</p><p>3524次新增合成闭环仿真；全部原始PID递推、指标及独立对象回放通过。S/T为有限参数网格上的数值峰值，未证明全域或非线性鲁棒稳定。</p>'+images+'<p><a href="summary.json">完整结论</a></p><pre>'+html.escape(json.dumps(summary,ensure_ascii=False,indent=2))+'</pre>',encoding="utf8")
    atomic_json(out/"checksums.json",{p.relative_to(out).as_posix():sha(p) for p in sorted(out.rglob('*')) if p.is_file()})
    print(json.dumps(dict(new_figures=len(figures),outcome="no_replacement",new_runs=summary["total_new_research_runs"],counterfactuals=cf),ensure_ascii=False))

if __name__=="__main__":main()
