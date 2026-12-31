"""Regenerate both figures solely from the published evidence tables."""
from pathlib import Path
import csv
import json

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle

ROOT = Path(__file__).resolve().parents[1]
DATA, DEST = ROOT / "reports/log-weak-05", ROOT / "docs/design"
INK, GREY, RULE, LIGHT = "#142f42", "#536a78", "#d7e3ea", "#ecf6f4"
TEAL, BLUE, RED, GOLD = "#00776b", "#286aa4", "#b04624", "#d09738"
plt.rcParams.update({"font.family": ["Microsoft YaHei", "DejaVu Sans"],
                     "font.size": 10, "text.color": INK, "axes.labelcolor": GREY,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "axes.spines.left": False, "axes.spines.bottom": False,
                     "xtick.color": GREY, "ytick.color": GREY, "axes.unicode_minus": False,
                     "svg.hashsalt": "controlstresslab-weak-05"})


def load(name):
    with (DATA / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def canvas(title, intro, tag):
    fig = plt.figure(figsize=(13.2, 6.45))
    fig.text(.043, .92, "CONTROLSTRESSLAB     /     05     /     " + tag, color=TEAL,
             weight="bold", fontsize=12)
    fig.text(.957, .92, "240 个验证工况     ·     1,440 个任务     ·     合成仿真",
             ha="right", color=GREY, fontsize=11)
    fig.text(.043, .824, title, fontsize=20, weight="bold")
    fig.text(.043, .755, intro, color=GREY, fontsize=12)
    return fig


def export(fig, name):
    for extension in ("png", "svg"):
        fig.savefig(DEST / ("log-weak-05-" + name + "." + extension),
                    dpi=145, facecolor="white", metadata={"Date": None} if extension == "svg" else {})
    plt.close(fig)


def budget():
    table = {(r["method"], r["noise"], r["truth"]): r for r in load("groups.csv")}
    fig = canvas("同样追加 545 次复测，优先复测接近报警线的记录多判对约 45 个",
                 "单次诊断判对 563 个微小变化。下图只计算追加复测后新判对的数量，正常误报单独列出。", "复测成本")
    main = fig.add_axes([.242, .21, .367, .434])
    main.set_xlim(0, 140)
    main.set_ylim(-.5, 3.5)
    main.set_yticks([])
    main.set_xticks(range(0, 141, 20))
    main.grid(axis="x", color=RULE, linewidth=.8)
    main.tick_params(length=0, pad=6)
    main.set_axisbelow(True)
    for x, txt, align in [(.043, "方法", "left"), (.242, "新增判对数量", "left"),
                          (.691, "复测次数", "center"), (.808, "共判对 / 960", "center"),
                          (.918, "误报 / 480", "center")]:
        fig.text(x, .67, txt, fontsize=11, ha=align, weight="bold")
    first = float(table["single", "both", "weak"]["correct"])
    methods = (("single", "校正单次"), ("uniform_expected", "均匀复测的期望"),
               ("selective", "选择复测"), ("all_negative", "未报警全复测"))
    for i, (key, label) in enumerate(methods):
        y = .21 + .434 * (3.5 - i) / 4
        totals = table[key, "both", "all"]
        n = float(table[key, "both", "weak"]["correct"])
        extra = n - first
        shade = TEAL if i == 2 else INK
        fill = [GREY, BLUE, TEAL, "#9bb1bf"][i]
        weight = "bold" if i == 2 else "normal"
        main.barh(3 - i, extra, height=.44, color=fill)
        main.text(extra + 2, 3 - i, f"{extra:.2f}" if i == 1 else f"{extra:.0f}",
                  va="center", color=shade, weight="bold", fontsize=11)
        fig.text(.043, y, label, va="center", color=shade, weight=weight, fontsize=12)
        for x, value in ((.691, float(totals["repeats"])), (.808, n), (.918, float(totals["false_alarm"]))):
            fig.text(x, y, f"{value:.2f}" if value % 1 else f"{value:.0f}",
                     va="center", ha="center", fontsize=12, weight=weight, color=shade)
    fig.add_artist(Rectangle((.043, .039), .914, .082, transform=fig.transFigure, fc=LIGHT, ec="none"))
    fig.text(.056, .069, "少做 329 次，少判对 2 个", color=TEAL, fontsize=12, weight="bold")
    fig.text(.323, .069, "与全部未报警都复测相比，选择复测遗漏的两次机会均为相关噪声下的 2 mm 零偏。", fontsize=11)
    export(fig, "budget")


def scatter():
    data = load("pairs.csv")
    limits = json.loads((DATA / "checks.json").read_text(encoding="utf-8"))["thresholds"]
    lower, upper = limits["L"], limits["U"]
    fig = canvas("相关噪声下，复测更容易找回负载变化，微小零偏仍难识别",
                 "每点是一项诊断。浅绿色带内会追加复测，超过横虚线才会在复测后报警。带外的第二次数据只用于离线比较。",
                 "复测区间")
    for i, (kind, title) in enumerate((("normal", "正常对照"), ("bias", "2 mm 零偏"), ("load", "0.02 N 负载差"))):
        subset = [r for r in data if r["noise"] == "ar80" and r["truth"] == kind]
        count = sum(r["selective"] == r["truth"] for r in subset)
        x0 = .081 + .312 * i
        ax = fig.add_axes([x0, .242, .255, .394])
        ax.set_xlim(0, 6.2)
        ax.set_ylim(0, 8)
        ax.set_xticks(range(7))
        ax.set_yticks([0, 2, 4, 6, 8])
        ax.tick_params(length=0, pad=5, labelsize=9)
        ax.axvspan(lower, upper, facecolor="#d7efe9", zorder=0)
        ax.grid(color=RULE, linewidth=.6, zorder=1)
        ax.axhline(upper, color=INK, linestyle=(0, (4, 3)), lw=1, zorder=2)
        ax.axvline(upper, color=INK, lw=1, zorder=2)
        groups = {c: [] for c in (GREY, RED, TEAL, GOLD)}
        for r in subset:
            if r["all_negative"] == kind != r["selective"]:
                c = GOLD
            elif r["selective"] != kind:
                c = RED
            elif r["single"] != kind:
                c = TEAL
            else:
                c = GREY
            groups[c].append((float(r["score"]), float(r["score2"])))
        for color, points in groups.items():
            if points:
                xs, ys = zip(*points)
                ax.scatter(xs, ys, s=70 if color == GOLD else 22, alpha=.78 if color != GREY else .53,
                           marker="D" if color == GOLD else "o", c=color, linewidths=.38, edgecolor="white", zorder=3)
        if not i:
            ax.set_ylabel("两次合并分数")
        ax.set_xlabel("首次校正分数", labelpad=6)
        fig.text(x0, .666, title, weight="bold", fontsize=12)
        fig.text(x0 + .255, .666, f"判对 {count} / 240", ha="right", color=TEAL, weight="bold", fontsize=11)
    keys = (("首次已判对并保持", GREY), ("复测后判对", TEAL),
            ("误报、漏检或归因错误", RED), ("未选中但复测可判对", GOLD))
    fig.legend([Line2D([], [], linestyle="none", marker="D" if c == GOLD else "o", markersize=7, color=c)
                for k, c in keys], [k for k, c in keys], loc="lower center", bbox_to_anchor=(.5, .027), ncol=4,
               frameon=False, columnspacing=2.6, fontsize=11)
    export(fig, "scatter")


if __name__ == "__main__":
    budget()
    scatter()
