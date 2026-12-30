"""Saved outcomes only. Every exported PNG has an SVG counterpart."""
from .experiment import read_trace

COLORS=("#8393aa","#43b6a0","#cfeb44","#bd8bda","#e0a661","#db7289")


def draw(figure,folder,summary,records,c,mode="discovery",record=None):
    figure.clear()
    if mode=="trajectory":
        ax=figure.add_subplot(211);control=figure.add_subplot(212,sharex=ax)
        r=record or next((x for x in records if x["issues"]),records[0])
        rows=read_trace(folder,r);t=[x["time_s"] for x in rows]
        ax.plot(t,[x["reference"] for x in rows],ls="--",color=COLORS[0],label="Reference")
        ax.plot(t,[x["output"] for x in rows],color=COLORS[2],label="Output")
        actions=[x for x in rows if x.get("applied_input") is not None]
        control.step([x["time_s"] for x in actions],[x["applied_input"] for x in actions],where="post",color=COLORS[1],label="Applied input")
        control.axhline(r["input_limit"],ls=":",color=COLORS[4]);control.axhline(-r["input_limit"],ls=":",color=COLORS[4])
        ax.set_title(r["case_id"]+" | "+r["requirement"]);ax.set_ylabel(r["units"]["output"])
        control.set_ylabel(r["units"]["input"]);control.set_xlabel("Time / s");ax.legend();control.legend()
    elif mode=="map":
        ax=figure.add_subplot();axes=c["axes"];ys=axes[1]["key"] if len(axes)>1 else None
        for j,method in enumerate(c["methods"]):
            group=[r for r in records if r["method"]==method]
            ax.scatter([r["point"][axes[0]["key"]] for r in group],
                [r["point"][ys] if ys else r["step"] for r in group],s=28,c=COLORS[j],alpha=.6,label=method)
            failures=[r for r in group if r["issues"]]
            ax.scatter([r["point"][axes[0]["key"]] for r in failures],
                [r["point"][ys] if ys else r["step"] for r in failures],s=55,facecolors="none",edgecolors=COLORS[j])
        ax.set_xlabel(axes[0]["key"]);ax.set_ylabel(ys or "Evaluation step");ax.set_title("Observed search inputs | rings: requirement or run failures")
        ax.legend(fontsize=8,ncol=2)
    else:
        ax=figure.add_subplot()
        key={"discovery":"failure_types","coverage":"constraints_found","violations":"violating_runs"}.get(mode,"failure_types")
        for j,method in enumerate(c["methods"]):
            groups=[[r for r in summary["curves"] if r["method"]==method and r["seed"]==seed] for seed in c["seeds"]]
            if not all(groups):continue
            means=[sum(g[k][key] for g in groups)/len(groups) for k in range(c["budget"])]
            xs=list(range(1,c["budget"]+1))
            for g in groups:ax.plot(xs,[x[key] for x in g],c=COLORS[j],alpha=.15,lw=.8)
            ax.plot(xs,means,label=method,c=COLORS[j],lw=2.5)
        ax.axvline(c["initial"],color=COLORS[0],ls=":",lw=1)
        ax.set_xlabel("Closed-loop evaluations per method (initial included)")
        ax.set_ylabel(key);ax.set_title("Development pilot | bold: mean; thin: individual seeded searches")
        ax.legend(fontsize=8,ncol=2)
    for ax in figure.axes:ax.grid(alpha=.15)


def build(output,summary,records,c):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    folder=output/"figures";folder.mkdir()
    for mode in ("discovery","coverage","violations","map","trajectory"):
        fig=Figure(figsize=(12.5,7),layout="constrained");FigureCanvasAgg(fig)
        draw(fig,output,summary,records,c,mode)
        fig.savefig(folder/(mode+".png"),dpi=160);fig.savefig(folder/(mode+".svg"))
