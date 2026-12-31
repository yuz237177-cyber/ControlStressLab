"""Render the prespecified diagnosis comparisons from the paired trial table."""
import csv
import hashlib
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import Rectangle
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs/log-diagnosis-04"
DEST = ROOT / "docs/design"
INK, SOFT, LIGHT = "#142F40", "#536B7A", "#DCE7EB"
TEAL, BLUE, RUST = "#007B70", "#3173A8", "#BD4D24"
COLORS = (TEAL, BLUE, RUST)
LABELS = ("正确归因", "误归因", "漏检")
CLASSES = ("normal", "bias", "delay", "load", "friction")
NAMES = ("正常", "零偏", "时延", "负载", "摩擦")
METHODS = (
    ("gated", "一致性检查后归因", "主方法"),
    ("profile", "估计质量后比较残差", "对照一"),
    ("nominal", "固定 1.15 kg 后比较残差", "对照二"),
)
LEVELS = (
    ("bias_small", "零偏  2 mm"),
    ("bias_large", "零偏  10 mm"),
    ("delay_small", "时延差  1 拍"),
    ("delay_large", "时延差  2 拍"),
    ("load_small", "负载差  0.02 N"),
    ("load_large", "负载差  0.10 N"),
    ("friction_small", "附加阻尼  0.05 N·s/m"),
    ("friction_large", "附加阻尼  0.20 N·s/m"),
)
plt.rcParams.update({
    "font.family": ["Microsoft YaHei", "DejaVu Sans"],
    "font.size": 10, "text.color": INK, "axes.labelcolor": SOFT, "axes.titlecolor": INK,
    "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
    "axes.edgecolor": LIGHT, "xtick.color": SOFT, "ytick.color": SOFT,
    "axes.unicode_minus": False, "svg.hashsalt": "log-diagnosis-04", "svg.fonttype": "path",
})


def read_pairs():
    path = OUT / "pairs.csv"
    receipt = OUT / "decision-check.json"
    if receipt.is_file():
        audit = json.loads(receipt.read_text(encoding="utf-8-sig"))
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if not audit["passed"] or audit["files"]["pairs.csv"] != digest:
            raise ValueError("Decision audit does not match the input table")
    with path.open(encoding="utf-8-sig", newline="") as f:
        pairs = list(csv.DictReader(f))
    stages = ["normal", *(stage for stage, _ in LEVELS)]
    expected = {(i, s) for s in stages for i in range(240)}
    keys = {(int(r["index"]), r["stage"]) for r in pairs}
    if keys != expected or len(pairs) != len(keys):
        raise ValueError("Expected exactly one row per condition and target stage")
    for r in pairs:
        if r["truth"] != r["stage"].split("_")[0] or any(
                r[k] not in CLASSES for k, _, _ in METHODS):
            raise ValueError("Unrecognized or inconsistent class labels")
    return pairs


def frame(title, subtitle, panel):
    fig = plt.figure(figsize=(12.5, 6.6), facecolor="white")
    fig.text(.04, .941, "CONTROLSTRESSLAB     /     04    /    " + panel,
             color=TEAL, weight="bold", fontsize=9.5)
    fig.text(.96, .941, "240 个工况    ·    合成仿真    ·    未做硬件验证",
             ha="right", fontsize=9.5, color=SOFT)
    fig.text(.04, .86, title, weight="bold", fontsize=17)
    fig.text(.04, .804, subtitle, fontsize=10, color=SOFT)
    return fig


def save(fig, tag):
    DEST.mkdir(parents=True, exist_ok=True)
    for ext in ("png", "svg"):
        path = DEST / f"log-diagnosis-04-{tag}.{ext}"
        fig.savefig(path, dpi=180, metadata={"Date": None} if ext == "svg" else {})
        print(path.name)
    plt.close(fig)


def matrix(pairs):
    fig = frame("三种方法如何区分正常日志和四类变化？",
                "行表示实际条件，列表示诊断结果。每格标注日志对数，颜色表示该格占同行的比例。",
                "故障归因")
    palette = LinearSegmentedColormap.from_list(
        "row_fraction", ["#F0F6F7", "#ABDCD4", "#5BAEA4", "#187F76", "#00534E"])
    for j, (field, caption, name) in enumerate(METHODS):
        counts = np.zeros((5, 5), dtype=int)
        for r in pairs:
            counts[CLASSES.index(r["truth"]), CLASSES.index(r[field])] += 1
        ratio = counts / counts.sum(axis=1, keepdims=True)
        left = .073 + .313 * j
        width = .257
        ax = fig.add_axes([left, .226, width, width * 12.5 / 6.6])
        fig.text(left + width / 2, .746, f"{name}   ·   {caption}", ha="center",
                 weight="bold", fontsize=11.3, color=TEAL if not j else INK)
        img = ax.imshow(ratio, cmap=palette, vmin=0., vmax=1., interpolation="nearest")
        for row, col in np.ndindex(counts.shape):
            shade = "white" if ratio[row, col] >= .6 else (SOFT if not counts[row, col] else INK)
            ax.text(col, row, str(counts[row, col]), ha="center", va="center",
                    color=shade, fontsize=11.7, weight="bold" if row == col else "normal")
        ax.set_xticks(range(5), NAMES)
        ax.set_yticks(range(5), NAMES)
        ax.set_xticks(np.arange(.5, 4.), minor=True)
        ax.set_yticks(np.arange(.5, 4.), minor=True)
        ax.tick_params(which="both", length=0, pad=7)
        ax.grid(which="minor", color="white", lw=1.7)
        ax.spines["bottom"].set_visible(False)
        fig.text(left + width / 2, .125, f"五类平均召回率   {ratio.diagonal().mean():.2%}",
                 weight="bold", color=TEAL if not j else INK, fontsize=11, ha="center")
    fig.text(.04, .044, "正常对照 240 对，四类变化各 480 对。每个工况的九份复验共用同一条新噪声。",
             fontsize=9.5, color=SOFT)
    scale = fig.colorbar(img, cax=fig.add_axes([.698, .068, .254, .016]), orientation="horizontal")
    scale.set_ticks(np.linspace(0, 1, 5), labels=["0%", "25%", "50%", "75%", "100%"])
    scale.ax.tick_params(length=0, pad=4, labelsize=9)
    scale.outline.set_visible(False)
    save(fig, "matrix")


def strength(pairs):
    fig = frame("不同变化强度下，漏检与误归因各有多少？",
                "主方法先检查两条日志是否存在矛盾，再选择最能解释偏差的原因。每行对应 240 对日志。",
                "分组检验")
    normal = [r for r in pairs if r["stage"] == "normal"]
    alarms = sum(r["gated"] != "normal" for r in normal)
    fig.text(.04, .731, f"正常对照    误报 {alarms} / {len(normal)} 对（{alarms / len(normal):.2%}）",
             color=INK, weight="bold", fontsize=11)
    ax = fig.add_axes([.206, .17, .52, .522])
    pos = np.array([i + .36 * (i // 2) for i in range(len(LEVELS))])
    tx = (.782, .857, .932)
    for x, name, color in zip(tx, LABELS, COLORS):
        fig.add_artist(Rectangle((x - .032, .731), .011, .019, transform=fig.transFigure,
                                 facecolor=color, edgecolor="none"))
        fig.text(x + .006, .74, name, color=INK, ha="center", va="center", fontsize=9.6)
    for y, (stage, _) in zip(pos, LEVELS):
        group = [r for r in pairs if r["stage"] == stage]
        good = sum(r["gated"] == r["truth"] for r in group)
        missed = sum(r["gated"] == "normal" for r in group)
        left = 0
        for x, size, color in zip(tx, (good, len(group) - good - missed, missed), COLORS):
            ax.barh(y, size, height=.66, left=left, color=color)
            ax.text((x - .206) / .52, y, str(size), transform=ax.get_yaxis_transform(),
                    ha="center", va="center", clip_on=False, fontsize=11,
                    weight="bold" if size else "normal", color=color if size else SOFT)
            left += size
    ax.set_xlim(0, 240)
    ax.set_ylim(pos[-1] + .6, -.6)
    ax.set_yticks(pos, [name for _, name in LEVELS])
    ax.set_xticks(range(0, 241, 40))
    ax.tick_params(length=0, pad=8)
    ax.set_axisbelow(True)
    ax.grid(axis="x", color=LIGHT, lw=.8)
    ax.set_xlabel("日志对数", labelpad=5)
    for y in (pos[1::2][:-1] + pos[2::2]) / 2:
        ax.axhline(y, xmin=-.31, xmax=1.45, clip_on=False, color=LIGHT, lw=.7)
    fig.text(.04, .043, "误归因表示已报警但原因判断错误，漏检表示发生变化却判为正常。每拍 20 ms。"
             "正常对照单独统计。", color=SOFT, fontsize=9.5)
    save(fig, "strength")


if __name__ == "__main__":
    dataset = read_pairs()
    matrix(dataset)
    strength(dataset)
