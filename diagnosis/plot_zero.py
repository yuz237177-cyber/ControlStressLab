"""Draw the pre-registered comparison and reference-position counterexample."""
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.patches import Patch, Rectangle

ROOT = Path(__file__).resolve().parents[1]
DATA, DEST = ROOT / "reports/log-zero-06", ROOT / "docs/design"
INK, GREY, RULE, LIGHT = "#142f42", "#536a78", "#d7e3ea", "#ecf6f4"
TEAL, BLUE, RED = "#00776b", "#286aa4", "#ac4f28"
plt.rcParams.update({"font.family": ["Microsoft YaHei", "DejaVu Sans"], "font.size": 11,
                     "text.color": INK, "axes.labelcolor": GREY, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.spines.left": False, "axes.spines.bottom": False,
                     "xtick.color": GREY, "ytick.color": GREY, "axes.unicode_minus": False,
                     "svg.hashsalt": "controlstresslab-zero-06"})


def read(name):
    with (DATA / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def canvas(title, sub, caption):
    fig = plt.figure(figsize=(13.2, 6.45))
    fig.text(.046, .922, "CONTROLSTRESSLAB     /     06     /     " + caption, color=TEAL,
             weight="bold", fontsize=12)
    fig.text(.954, .922, "240 个基础工况     ·     相关噪声     ·     合成仿真",
             ha="right", color=GREY, fontsize=11)
    fig.text(.046, .823, title, fontsize=20, weight="bold")
    fig.text(.046, .757, sub, color=GREY, fontsize=12)
    return fig


def save(fig, name, note):
    fig.add_artist(Rectangle((.045, .035), .91, .082, transform=fig.transFigure, fc=LIGHT, ec="none"))
    fig.text(.06, .065, note, color=TEAL, fontsize=11, weight="bold")
    for ext in ("png", "svg"):
        fig.savefig(DEST / ("log-zero-06-" + name + "." + ext), dpi=135,
                    facecolor="white", metadata={"Date": None} if ext == "svg" else {})
    plt.close(fig)


def cost():
    data = {(r["method"], r["state"]): r for r in read("groups.csv") if r["noise"] == "ar80"}
    fig = canvas("同样多测 24 秒，静止读数更适合识别零偏，动态复测更适合识别负载变化",
                 "每类 240 个任务。前后各采 12 秒零点读数，或重做一对 12 秒动态实验。仅比较净采样时间。", "方法对照")
    axes = fig.add_axes([.193, .204, .547, .427])
    axes.set_xlim(0, 250)
    axes.set_ylim(-.5, 2.5)
    axes.set_xticks(range(0, 241, 40))
    axes.set_yticks([])
    axes.set_axisbelow(True)
    axes.grid(axis="x", color=RULE)
    axes.tick_params(length=0, pad=7)
    keys = (("repeat24", "动态复测", BLUE), ("zero24", "静止读数", TEAL), ("guard24", "静止加动态复核", RED))
    fig.legend([Patch(color=c) for _, _, c in keys], [s for _,s,_ in keys], loc="center",
               bbox_to_anchor=(.39, .68), ncol=3, frameon=False, fontsize=11)
    fig.text(.872, .668, "静止相对动态", ha="center", fontsize=11, weight="bold")
    for i, (state, title, size) in enumerate((("bias", "恒定零偏", "±2 mm"), ("drift", "线性漂移", "0 至 ±4 mm"),
                                             ("load", "负载变化", "0.02 N"))):
        y = .204 + .427*(2.5-i)/3
        fig.text(.046, y+.006, title, fontsize=13, weight="bold")
        fig.text(.046, y-.037, size, color=GREY)
        for j,(key, _, c) in enumerate(keys):
            hit = int(data[key, state]["correct"])
            ypos = 2-i + (1-j)*.23
            axes.barh(ypos, hit, height=.176, color=c)
            axes.text(hit+2, ypos, str(hit), ha="left", va="center", fontsize=10, weight="bold", color=c)
        diff = int(data["zero24", state]["correct"]) - int(data["repeat24", state]["correct"])
        fig.text(.872, y, f"{diff:+d}", fontsize=18, color=TEAL if diff>0 else RED, weight="bold", ha="center", va="center")
    save(fig, "cost", "零位准确时，静止方案在正常组误报 2/240。若把夹具放偏 2 mm，同一批相关噪声下的正常组会误报 218/240。")


def paired():
    def select(name, truth):
        return {int(r["index"]): r for r in read(name) if r["truth"] == truth and r["noise"] == "ar80"}
    real, misplaced = select("pairs.csv", "bias"), select("fixture.csv", "normal")
    assert real.keys() == misplaced.keys() and len(real) == 240
    assert all(r["z"] == misplaced[i]["z"] for i,r in real.items())
    fig = canvas("同样的静止文件，既可能是传感器偏了，也可能是夹具放错了",
                 "每点代表一次判断。按静止候选方向对齐动态分数，右上区域同时通过静止报警和动态方向复核。", "零位压力测试")
    for j, (sample, title) in enumerate(((real, "目标有 2 mm 恒定零偏"), (misplaced, "目标正常，夹具偏移 2 mm"))):
        left = .097 + .467*j
        ax = fig.add_axes([left, .233, .372, .377])
        points = []
        for row in sample.values():
            x = float(row["long_score"])
            y = float(row["first_c"] if row["long_cause"]=="bias" else row["first_d"])
            y *= 1 if float(row["long_estimate_mm"]) > 0 else -1
            points.append((x,y,x>3.30 and y>1.645))
        ax.set_xlim(0, 8.5)
        ax.set_ylim(-4.5, 7.5)
        ax.add_patch(Rectangle((3.30, 1.645), 8.5-3.30, 7.5-1.645, color=LIGHT))
        assert all(0 <= x <= 8.5 and -4.5 <= y <= 7.5 for x,y,_ in points)
        ax.grid(color=RULE, linewidth=.65)
        ax.tick_params(length=0, pad=5, labelsize=9)
        ax.axvline(3.3,color=INK,ls="--",lw=1.1)
        ax.axhline(1.645,color=INK,ls="--",lw=1.1)
        for flag, c in ((False, "#829cae"), (True, RED if j else TEAL)):
            x,y = zip(*[(x,y) for x,y,on in points if on == flag])
            ax.scatter(x,y,c=c,s=23,alpha=.8,edgecolors="white",linewidths=.4,zorder=4)
        ax.set_xlabel("静止分数", labelpad=5)
        if not j:
            ax.set_ylabel("动态方向分数")
        fig.text(left,.65,title,fontsize=12,weight="bold")
        count = sum(p[2] for p in points)
        fig.text(left+.372,.65,f"复核采信 {count} 个",ha="right",color=RED if j else TEAL,weight="bold")
    save(fig, "fixture", "同一夹具错误下，动态复核使误报从 218 降至 11 个。零位准确时，恒定零偏判对数也从 210 降至 144 个。")


if __name__ == "__main__":
    cost()
    paired()
