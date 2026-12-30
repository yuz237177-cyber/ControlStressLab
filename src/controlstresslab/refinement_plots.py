"""Raw-record plots for counterexample refinement; no simulations or candidate selection."""
from .experiment import read_trace
from .tuning_protocol import THRESHOLDS

COLORS=("#687c97","#087e8b")


def build(output,summary,records,validation):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    target=output/"figures"
    if target.exists() and any(target.iterdir()):raise FileExistsError("Preserve existing refinement figures")
    target.mkdir(exist_ok=True)
    def new():
        f=Figure(figsize=(12,7),layout="constrained");FigureCanvasAgg(f);return f
    def save(f,name):
        for ax in f.axes:ax.grid(alpha=.15)
        f.savefig(target/(name+".png"),dpi=160);f.savefig(target/(name+".svg"))
    if not validation:
        f=new();ax=f.add_subplot();cs=summary["candidates"]
        points=ax.scatter([c["score"][5] for c in cs],[c["score"][1] for c in cs],
            c=[c["parameters"]["derivative_filter_s"] for c in cs],cmap="viridis",s=50)
        best=summary["selected"]
        if best is not None:ax.scatter(best["score"][5],best["score"][1],s=220,marker="*",c="#c75036",label="Frozen selection")
        ax.set_xlabel("Mean applied-input variation rate / (1/s)");ax.set_ylabel("Development cases violating any requirement")
        ax.set_title("Same development inputs, unchanged requirements" if best is not None else "No feasible candidate | development observations")
        if best is not None:ax.legend()
        f.colorbar(points,ax=ax,label="Derivative filter / s");save(f,"development-candidates")
        f=new();left=f.add_subplot(211);right=f.add_subplot(212)
        for ax,key,title in ((left,"normalized_rmse","Normalized RMSE"),(right,"input_variation_rate","Input variation / (1/s)")):
            for cid in range(min(6,len(cs))):
                g=[r for r in records if r["candidate_id"]==cid and r["metrics"][key] is not None]
                ax.scatter([cs[cid]["parameters"]["derivative_filter_s"]]*len(g),[r["metrics"][key] for r in g],alpha=.6,s=24)
            ax.set_ylabel(title);ax.set_xlabel("Candidate derivative filter setting / s")
        save(f,"filter-diagnostic");return
    f=new()
    for j,(family,g) in enumerate(summary["groups"].items(),1):
        ax=f.add_subplot(1,len(summary["groups"]),j);names=["any requirement",*THRESHOLDS]
        for role,label,color,shift in (("baseline","Original",COLORS[0],-.18),("improved","Refined",COLORS[1],.18)):
            values=[g[role]["unsuccessful"],*(g[role]["violations"][k] for k in THRESHOLDS)]
            ax.bar([i+shift for i in range(4)],values,width=.36,color=color,label=label)
        ax.set_xticks(range(4),names,rotation=25,ha="right");ax.set_ylabel("Paired cases, fixed finite set")
        ax.set_title(f"{family} | {g['baseline']['runs']} inputs");ax.legend()
    save(f,"requirements-before-after")
    f=new()
    for j,key in enumerate(THRESHOLDS.values(),1):
        ax=f.add_subplot(1,3,j)
        for cid,label,color in ((0,"Original",COLORS[0]),(1,"Refined",COLORS[1])):
            values=sorted(r["metrics"][key] for r in records if r["candidate_id"]==cid and r["metrics"][key] is not None)
            if values:ax.plot(values,[(i+1)/len(values) for i in range(len(values))],label=label,color=color)
        # Read the run's frozen configuration rather than reconstructing performance.
        import json
        c=json.loads((output/"config.json").read_text(encoding="utf8"))
        limit=c["thresholds"][next(k for k,v in THRESHOLDS.items() if v==key)]
        if limit is not None:ax.axvline(limit,color="#c75036",ls="--",label="Requirement")
        ax.set_xlabel(key);ax.set_ylabel("Fraction of this finite check set");ax.legend(fontsize=8)
    save(f,"metric-distributions")
    f=new();ax=f.add_subplot()
    for cid,label,color in ((0,"Original",COLORS[0]),(1,"Refined",COLORS[1])):
        g=[r for r in records if r["candidate_id"]==cid and r["metrics"]["status"]=="completed"]
        ax.scatter([r["metrics"]["normalized_rmse"] for r in g],[r["metrics"]["input_variation_rate"] for r in g],c=color,label=label,s=24,alpha=.65)
    ax.set_xlabel("Normalized RMSE");ax.set_ylabel("Applied-input variation / (1/s)");ax.set_title("Paired frozen checks | all outcomes retained");ax.legend();save(f,"error-action-tradeoff")
    baseline=[r for r in records if r["candidate_id"]==0];after=[r for r in records if r["candidate_id"]==1]
    def maximum(group,key):return max(group,key=lambda r:r["metrics"][key] if r["metrics"][key] is not None else 1e100)
    examples=[("original-worst-action",maximum(baseline,"input_variation_rate")),("original-worst-error",maximum(baseline,"normalized_rmse")),("refined-worst-error",maximum(after,"normalized_rmse"))]
    for name,r in examples:
        pair=sorted([x for x in records if x["stimulus_sha256"]==r["stimulus_sha256"]],key=lambda x:x["candidate_id"])
        f=new();axes=f.subplots(3,1,sharex=True)
        for x,color,label in zip(pair,COLORS,("Original","Refined")):
            rows=read_trace(output,x);times=[p["time_s"] for p in rows]
            axes[0].plot(times,[p["output"] for p in rows],c=color,label=label)
            axes[1].plot(times,[p["reference"]-p["output"] if p["output"] is not None else None for p in rows],c=color)
            actions=[p for p in rows if p["applied_input"] is not None]
            axes[2].step([p["time_s"] for p in actions],[p["applied_input"] for p in actions],where="post",c=color)
        ref=read_trace(output,pair[0]);axes[0].plot([p["time_s"] for p in ref],[p["reference"] for p in ref],ls="--",c="#c75036",label="Reference")
        axes[0].set_title(name+" | same input, noise and delay");axes[0].legend()
        for ax,label in zip(axes,("Output","Error","Applied input")):ax.set_ylabel(label)
        axes[2].set_xlabel("Time / s");save(f,name)
