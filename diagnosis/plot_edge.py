"""04C. Render the seven conditions at the five-sample delay boundary."""
import csv
from collections import Counter
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.patches import Rectangle

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "reports/log-diagnosis-04"
DEST = ROOT / "docs/design"
INK, SOFT, LIGHT = "#142F40", "#536B7A", "#DCE7EB"
TEAL, BLUE, RUST = "#007B70", "#3173A8", "#BD4D24"
ORDER = (
    ("delay_minus", "实际时延  4 拍"),
    ("delay_minus_two", "实际时延  3 拍"),
    ("friction_low", "附加阻尼  0.05 N·s/m"),
    ("friction_high", "附加阻尼  0.20 N·s/m"),
    ("bias_small", "零偏  ±2 mm"),
    ("load_small", "负载差  0.02 N"),
    ("normal", "正常对照"),
)


def read_csv(name):
    with (TABLES / name).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def load():
    groups = {row["stage"]: {k: int(v) for k, v in row.items() if k != "stage"}
              for row in read_csv("04c-groups.csv")}
    # A wrong decision is not necessarily a miss. Check that distinction in the pair table.
    pairs = read_csv("04c-pairs.csv")
    misses = Counter(r["stage"] for r in pairs if r["truth"] != "normal" and r["refined"] == "normal")
    for stage, _ in ORDER:
        rows = [r for r in pairs if r["stage"] == stage]
        g = groups[stage]
        if len(rows) != g["n"] or len({r["index"] for r in rows}) != g["n"]:
            raise ValueError("Incomplete group " + stage)
        for method in ("profile", "refined"):
            if sum(r[method] == r["truth"] for r in rows) != g[method]:
                raise ValueError("Incorrect count in " + stage)
        if misses[stage] != g["n"] - g["refined"]:
            raise ValueError("Residual errors include non-misses")
    if any(sum(groups[s][k] for s, _ in ORDER) != v for k, v in groups["all"].items()):
        raise ValueError("Aggregate mismatch")
    if len(pairs) != groups["all"]["n"] or set(misses) != {"bias_small", "load_small"}:
        raise ValueError("Review the figure narrative")
    return groups, misses


def render():
    groups, misses = load()
    total, main = groups["all"], groups["delay_or_friction"]
    n = groups["normal"]["n"]
    plt.rcParams.update({
        "font.family": ["Microsoft YaHei", "DejaVu Sans"], "font.size": 10,
        "text.color": INK, "axes.edgecolor": LIGHT, "xtick.color": SOFT, "ytick.color": INK,
        "axes.unicode_minus": False, "svg.hashsalt": "log-diagnosis-04c", "svg.fonttype": "path",
    })
    fig = plt.figure(figsize=(12.5, 5.65), facecolor="white")
    fig.text(.04, .934, "CONTROLSTRESSLAB     /     04C    /    时延边界补测", color=TEAL,
             weight="bold", fontsize=9.5)
    fig.text(.96, .934, f"{n} 个工况    ·    {total['n']} 对日志    ·    合成仿真", color=SOFT,
             ha="right", fontsize=9.5)
    fig.text(.04, .84, f"申报时延 5 拍时，分别估计质量后修复了 {total['fixed']} 个归因错误",
             weight="bold", fontsize=18)
    fig.text(.04, .772, f"时延与摩擦两类的正确归因数从 {main['profile']} 增至 {main['refined']} / {main['n']}。"
             f"全部条件下，正确判断从 {total['profile']} 增至 {total['refined']} / {total['n']}，新增错误 {total['worse']} 个。",
             color=SOFT, fontsize=10.5)
    fig.text(.04, .68, f"每组 {n} 对", weight="bold", fontsize=10.5)
    fig.text(.218, .68, "错误对数    /    越少越好", color=SOFT, fontsize=10)
    methods = (("profile", "共用质量", BLUE), ("refined", "分别估计", TEAL))
    cols = (.775, .866)
    for x, (_, name, color) in zip(cols, methods):
        fig.add_artist(Rectangle((x-.037, .68), .011, .022, transform=fig.transFigure,
                                 facecolor=color, edgecolor="none"))
        fig.text(x+.006, .69, name, fontsize=10, ha="center", va="center", weight="bold")
    fig.text(.953, .69, "修复", ha="right", va="center", fontsize=10, weight="bold")
    ax = fig.add_axes([.218, .177, .485, .47])
    positions = [0, 1, 2, 3, 4.32, 5.32, 6.32]
    for y, (stage, _) in zip(positions, ORDER):
        group = groups[stage]
        for x, off, (key, _, color) in zip(cols, (-.175, .175), methods):
            errors = group["n"] - group[key]
            ax.barh(y + off, errors, height=.30, color=color)
            ax.text((x-.218)/.485, y, str(errors), transform=ax.get_yaxis_transform(),
                    ha="center", va="center", clip_on=False, fontsize=11,
                    weight="bold" if errors else "normal", color=color if errors else SOFT)
        fixed = group["fixed"]
        ax.text((.936-.218)/.485, y, str(fixed), transform=ax.get_yaxis_transform(),
                ha="center", va="center", fontsize=11, color=TEAL if fixed else SOFT,
                weight="bold" if fixed else "normal", clip_on=False)
    ax.axhline(3.66, xmin=-.36, xmax=1.53, color=LIGHT, lw=.8, clip_on=False)
    for spine in ("left", "right", "top"):
        ax.spines[spine].set_visible(False)
    ax.set_xlim(0, 80)
    ax.set_xticks(range(0, 81, 10))
    ax.set_ylim(6.84, -.52)
    ax.set_yticks(positions, [s for _, s in ORDER])
    ax.tick_params(length=0, pad=7)
    ax.set_axisbelow(True)
    ax.grid(axis="x", color=LIGHT, lw=.8)
    fig.text(.04, .046, f"仍有 {sum(misses.values())} 对漏检", color=RUST, fontsize=11, weight="bold")
    fig.text(.178, .046, f"零偏 {misses['bias_small']} 对，负载变化 {misses['load_small']} 对。"
             "本次修正只复查已判为时延或摩擦的记录，保留原报警结果。", color=SOFT, fontsize=10)
    for ext in ("png", "svg"):
        path = DEST / f"log-diagnosis-04-edge.{ext}"
        fig.savefig(path, dpi=180, metadata={"Date": None} if ext == "svg" else {})
        print(path.name)
    plt.close(fig)


if __name__ == "__main__":
    render()
