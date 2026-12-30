"""Offline comparison of the R4 counterexamples and their paired development runs."""
import argparse
import csv
from html import escape
import json
import math
import os
from pathlib import Path
import sys
from urllib.parse import quote

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from controlstresslab.experiment import atomic_json, sha
from controlstresslab.tuning_protocol import digest, input_payload

HISTORY = ROOT / "outputs/preview-r4-margin-noise-01"
PREVIOUS = ROOT / "outputs/preview-tenth-second-2026-11-03"
STAGES = {"diagnosis": "反例与对照", "screen": "小样复核", "regression": "开发回归",
          "fresh": "冻结后新输入", "long": "120 秒恢复"}
SEGMENTS = ("启动", "扰动前余段", "首个可区分采样前", "负载余段", "撤载后")
COLORS = ("#62aff8", "#b1c2d8", "#f2d565", "#55d9bf", "#ff947b")
SSE_LIMIT = (0.05 * 0.5)**2 * (12 - .5)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_runs(root, folder):
    plan, records = read(folder / "plan.json"), read(folder / "results.json")
    keys = {(r["candidate_id"], r["case_index"]) for r in records}
    if len(keys) != len(records) or len(records) > plan["expected_runs"]:
        raise ValueError(f"Duplicate or unexpected runs in {folder}")
    if "input_sha256" in plan:
        for row in records:
            if plan["input_sha256"][row["case_index"]] != row["input_sha256"]:
                raise ValueError(f"Unexpected input for {row['trace_file']}")
    audit = folder / "independent-raw-audit.json"
    verified = None
    if audit.is_file():
        receipt = read(audit)
        verified = receipt["passed"] and len(records) == receipt.get("records", len(records)) == plan["expected_runs"]
        if verified and "files_sha256" in receipt:
            for name in ("plan.json", "results.json"):
                file = folder / name
                if sha(file) != receipt["files_sha256"][file.relative_to(root).as_posix()]:
                    raise ValueError(f"Audit fingerprint mismatch for {file}")
    return plan, records, verified


def describe(config):
    d, c = config["disturbance"], config["conditions"]
    pulse = f'{d["amplitude"]:+g} N · {d["start_s"]:g} s 起 · 持续 {d["pulse_width_s"]:g} s' if d["amplitude"] else "无扰动"
    return f'{config["plant"]["mass_kg"]:.3g} kg · {pulse} · 延迟 {c["measurement_delay_s"]:g} s · 种子 {c["seed"]}'


def columns(path, *names):
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    return [np.array([float(r[k]) if r[k] else np.nan for r in rows]) for k in names]


def split_energy(path, row, config):
    """Partition whole-window SSE. A force at k first affects measurement k+1+delay."""
    t, dt, ref, y = columns(path, "time_s", "interval_s", "reference", "output")
    d, c = config["disturbance"], config["conditions"]
    if (c["evaluation_start_s"], c["duration_s"], c["reference_scale"]) != (.5, 12., .5):
        raise ValueError("Unexpected scoring window or normalization")
    bounds = [.5, 1.2]
    if d["amplitude"]:
        start = d["start_s"]
        bounds.extend((start, start + c["dt_s"] + c["measurement_delay_s"], start + d["pulse_width_s"]))
    bounds.append(12.)
    energy = (ref - y)**2 * dt
    parts = [float(energy[(t >= a-1e-12) & (t < b-1e-12)].sum()) for a, b in zip(bounds, bounds[1:])]
    if not math.isclose(math.sqrt(sum(parts) / 11.5) / .5, row["nrmse"], abs_tol=1e-12, rel_tol=0):
        raise ValueError(f"Segments disagree with full-window error in {path}")
    return dict(bounds_s=bounds, squared_error_m2_s=parts)


def rank(group):
    def maximum(key):
        return max(r[key] if r[key] is not None else math.inf for r in group)
    return sum(not r["passed"] for r in group), maximum("nrmse"), maximum("input_variation_rate"), group[0]["candidate_id"]


def paired(root, plan, records, preferred=None):
    old_plan, history, verified = load_runs(HISTORY, HISTORY)
    if verified is not True:
        raise ValueError("R4 source audit unavailable")
    originals = {r["input_sha256"]: r for r in history}
    origins = plan["origin_indices"]
    groups = {}
    for row in records:
        groups.setdefault(row["candidate_id"], []).append(row)
    complete = [rows for rows in groups.values() if len(rows) == len(origins) and all(r["nrmse"] is not None for r in rows)]
    shown = min(complete, key=rank)[0]["candidate_id"] if complete else None
    if preferred is not None:
        if not any(g[0]["candidate_id"] == preferred and all(r["passed"] for r in g) for g in complete):
            raise ValueError(f"Shortlisted C{preferred} did not pass diagnosis")
        shown = preferred
    panels = []
    for i, origin in enumerate(origins):
        cfg = plan["cases"][i]["config"]
        key = digest(input_payload(cfg))
        baseline = originals[key]
        if baseline["case_index"] != origin or old_plan["cases"][origin]["config"] != cfg:
            raise ValueError(f"R4 case index or configuration mismatch at {origin}")
        matches = sorted((r for r in records if r["case_index"] == i), key=lambda r: r["candidate_id"])
        runs = []
        for r in [baseline, *matches]:
            old = r is baseline
            path = (HISTORY if old else root) / r["trace_file"]
            if (r["input_sha256"] != key or digest(read(path.with_name("input.json"))) != key
                    or sha(path) != r["trace_sha256"]):
                raise ValueError(f"Unpaired input or invalid trace at {path}")
            entry = dict(id="R4" if old else f'C{r["candidate_id"]}', passed=r["passed"],
                         nrmse=r["nrmse"], variation=r["input_variation_rate"],
                         trace=Path(os.path.relpath(path, root)).as_posix())
            if r["status"] == "completed" and r["nrmse"] is not None:
                entry.update(split_energy(path, r, cfg))
                entry["delta_nrmse_points"] = 100 * (r["nrmse"] - baseline["nrmse"])
                reference = entry if old else runs[0]
                entry["delta_squared_error_m2_s"] = [v - a for v, a in zip(
                    entry["squared_error_m2_s"], reference["squared_error_m2_s"])]
            runs.append(entry)
        panels.append(dict(origin=origin, description=describe(cfg), input_sha256=key, runs=runs))
    return panels, shown


def save(fig, root, name):
    for ext in ("png", "svg"):
        fig.savefig(root / f"{name}.{ext}", dpi=155, bbox_inches="tight")
    plt.close(fig)
    return f'<a href="{name}.svg"><img loading="lazy" src="{name}.png" alt="{name}"></a>'


def plot_energy(root, panels):
    n = math.ceil(len(panels) / 2)
    count = max(len(p["runs"]) for p in panels)
    fig, axes = plt.subplots(n, 2, squeeze=False, figsize=(14, n*(count*.31+1.0)+1.3))
    maximum = max(100 * sum(r.get("squared_error_m2_s", [])) / SSE_LIMIT for p in panels for r in p["runs"])
    for ax, panel in zip(axes.flat, panels):
        runs = panel["runs"]
        x = np.zeros(len(runs))
        for k, label in enumerate(SEGMENTS):
            values = np.array([(r.get("squared_error_m2_s", []) + [0]*5)[k] for r in runs]) * 100 / SSE_LIMIT
            ax.barh(range(len(runs)), values, left=x, color=COLORS[k], height=.64, label=label)
            x += values
        ax.axvline(100, ls="--", lw=1, c="#fff")
        ax.set_xlim(0, 1.14 * max(100, maximum))
        ax.set_yticks(range(len(runs)), [r["id"] for r in runs])
        ax.invert_yaxis()
        ax.set_title(f'#{panel["origin"]}   {panel["description"]}', loc="left", fontsize=11)
        for i, r in enumerate(runs):
            label = f'{100*r["nrmse"]:.3f}%' if "squared_error_m2_s" in r else "未完成"
            ax.text(.993, i, label, transform=ax.get_yaxis_transform(), ha="right", va="center",
                    color="#eff6ff" if r["passed"] else "#ffab91", fontsize=9)
        ax.grid(axis="x", alpha=.12)
    if len(panels) % 2:
        axes.flat[-1].axis("off")
    fig.suptitle("平方误差占限额的百分比    /    虚线为 5% 门槛，右列为整窗 NRMSE", fontsize=15)
    fig.legend(*axes[0, 0].get_legend_handles_labels(), ncol=5, loc="upper center",
               bbox_to_anchor=(.5, .954), frameon=False)
    fig.tight_layout(rect=(0, 0, 1, .96))
    return save(fig, root, "repair-energy")


def screen_plot(root, plan, rows):
    """Pair by physical input and full noise sequence, including the earlier 768 runs."""
    archive = {}
    for base, path in ((HISTORY, HISTORY), (PREVIOUS, PREVIOUS / "duration-prior/full"),
                       (PREVIOUS, PREVIOUS / "validation-r4")):
        _, previous, verified = load_runs(base, path)
        if verified is not True:
            raise ValueError(f"Missing independent check at {path}")
        for row in previous:
            if row["method"] == "preview":
                archive[row["input_sha256"]] = (row, base / row["trace_file"])
    inputs = [digest(input_payload(c["config"])) for c in plan["cases"]]
    series = {"R4": [archive[key][0] for key in inputs]}
    for cid in sorted({r["candidate_id"] for r in rows}):
        matches = {r["input_sha256"]: r for r in rows if r["candidate_id"] == cid}
        series[f"C{cid}"] = [matches.get(key, {}) for key in inputs]
    fig, axes = plt.subplots(1, 2, sharey=True, figsize=(14, 2 + len(inputs)*max(.36, len(series)*.12)))
    y = np.arange(len(inputs))
    for ax, field, unit, limit in zip(axes, ("nrmse", "input_variation_rate"), ("NRMSE (%)", "动作变化率 (/s)"), (5, 2)):
        ax.axvline(limit, ls="--", color="#ffab91", lw=1.3)
        for i, (name, data) in enumerate(series.items()):
            values = [r.get(field) for r in data]
            x = np.asarray(values, dtype=float) * (100 if field == "nrmse" else 1)
            offset = (i - (len(series)-1)/2) * .68 / len(series)
            ax.scatter(x, y + offset, color=COLORS[(i+1) % len(COLORS)], marker="o^sDv"[i % 5], s=32, label=name)
        ax.set_xlabel(unit)
        ax.grid(alpha=.18)
        ax.set_axisbelow(True)
    titles = [f'{i}   {describe(c["config"])}' for i, c in enumerate(plan["cases"])]
    axes[0].set_yticks(y, titles, fontsize=9)
    axes[0].set_ylim(len(inputs)-.5, -.5)
    fig.suptitle("小样复核    /    同输入对照，虚线为各项上限", x=.04, ha="left", fontsize=14)
    fig.legend(*axes[0].get_legend_handles_labels(), ncol=min(6, len(series)), loc="upper right", frameon=False)
    fig.tight_layout()
    baselines = "　".join(link(os.path.relpath(archive[key][1], root), f"#{i}") for i, key in enumerate(inputs))
    return save(fig, root, "repair-screen") + f"<p>小样编号对应的 R4 原轨迹　{baselines}</p>"


def trajectories(root, panel, shown):
    baseline = panel["runs"][0]
    selected = next((r for r in panel["runs"] if r["id"] == f"C{shown}"), None)
    if not selected or "squared_error_m2_s" not in selected:
        return ""
    cfg = read((root / baseline["trace"]).with_name("config.json"))
    d = cfg["disturbance"]
    start, stop = d["start_s"], d["start_s"] + d["pulse_width_s"]
    fig, axes = plt.subplots(3, 2, figsize=(13.4, 8.1), width_ratios=(1, 1.8))
    windows = ((.5, 1.2), (start-.3, min(stop+1.65, 12)))
    for row, color, style in ((selected, "#42dec0", "-"), (baseline, "#ffac83", "--")):
        path = root / row["trace"]
        t, y, u, force = columns(path, "time_s", "output", "applied_input", "disturbance")
        k, m, estimate = columns(path.with_name("observer.csv"), "sample_index", "estimated_mass", "estimated_disturbance")
        s = k * cfg["conditions"]["dt_s"]
        kw = dict(color=color, ls=style, lw=1.85, label=f'{row["id"]}   {100*row["nrmse"]:.4f}%')
        for col, (left, right) in enumerate(windows):
            visible = (t >= left-1e-12) & (t <= right+.02)
            axes[0, col].plot(t[visible], 1000*(y[visible]-.5), **kw)
            axes[2, col].step(t, u, where="post", **kw)
        axes[1, 0].step(s, m, where="post", **kw)
        axes[1, 1].step(s, estimate, where="post", **kw)
    truth = dict(color="#b0c5dc", lw=1, ls=":")
    axes[1, 0].axhline(cfg["plant"]["mass_kg"], **truth)
    axes[1, 1].step(t, force, where="post", **truth)
    axes[0, 0].set_title("启动及预动作", loc="left")
    axes[0, 1].set_title("脉冲到来与撤载", loc="left")
    for col in range(2):
        axes[0, col].axhline(0, **truth)
        axes[0, col].set_ylabel("距目标偏差 (mm)")
        axes[1, col].set_ylabel("估计质量 (kg)" if col == 0 else "估计扰动力 (N)")
        axes[2, col].set_ylabel("实际控制力 (N)")
        axes[2, col].set_xlabel("时间 (s)")
        axes[2, col].set_ylim(-5.6, 5.6)
        for i, ax in enumerate(axes[:, col]):
            ax.grid(alpha=.13)
            if col == 0:
                ax.set_xlim(.5 if i == 0 else 0, 1.2)
                ax.axvspan(0, .5, color="#859ec7", alpha=.14)
            else:
                ax.set_xlim(*windows[1])
                ax.axvspan(start, stop, color="#d7b267", alpha=.12)
    fig.suptitle(f'#{panel["origin"]}   {panel["description"]}', x=.045, ha="left", fontsize=14)
    fig.legend(*axes[0, 0].get_legend_handles_labels(), ncol=2, loc="upper right", frameon=False)
    fig.tight_layout()
    slug = str(panel["origin"]).replace("新输入 ", "fresh-")
    return save(fig, root, f'repair-r4-{slug}')


def link(path, text):
    return f'<a href="{quote(Path(path).as_posix())}">{escape(text)}</a>'


def raw_links(root, trace):
    return " · ".join(link(Path(trace).with_name(name), title) for name, title in (
        ("trace.csv", "轨迹"), ("observer.csv", "估计"), ("input.json", "输入"), ("result.json", "结果"))
        if (root / trace).with_name(name).is_file())


def table(head, body):
    titles = "".join(f"<th>{item}</th>" for item in head.split())
    return f'<div class="scroll"><table><thead><tr>{titles}</tr></thead><tbody>{body}</tbody></table></div>'


def number(value, spec=".4f"):
    return format(value, spec) if value is not None else "—"


def comparison(root, panel, shown):
    title = f'#{panel["origin"]}　{panel["description"]}'
    runs = panel["runs"]
    names = SEGMENTS if len(runs[0]["squared_error_m2_s"]) == 5 else ("启动", "其余")
    body = ""
    for r in runs:
        values = r.get("squared_error_m2_s", [None]*len(names))
        cells = "".join(f"<td>{v*1e6:,.1f}</td>" if v is not None else "<td>—</td>" for v in values)
        body += (f'<tr><td>{r["id"]}</td><td class="{"good" if r["passed"] else "bad"}">{number(r["nrmse"], ".5%")}</td>'
                 f'<td>{number(r.get("delta_nrmse_points"), "+.5f")}</td>{cells}'
                 f'<td>{number(r["variation"])}</td><td>{raw_links(root, r["trace"])}</td></tr>')
    graph = "" if runs[0]["passed"] else trajectories(root, panel, shown)
    detail = table(f'方案 NRMSE 差值(百分点) {" ".join(names)} 动作(/s) 原始记录', body)
    return f'<section class="pair"><h3>{title}</h3>{graph}{detail}</section>'


def gates(row, long):
    if row["status"] != "completed":
        return [row["status"]]
    checks = [("动作", row["input_variation_rate"], 2.), ("截断", row["metrics"]["saturation_fraction"], .10),
              ("求解", row["solver_unsuccessful_steps"], 0), ("残差", row["maximum_projected_gradient"], 1e-7)]
    checks.append(("尾段", row["tail_max_error"], .01) if long else ("误差", row["nrmse"], .05))
    return [name for name, value, limit in checks if value is None or value > limit]


def fresh_pairs(root, rows):
    baseline = {r["input_sha256"]: r for r in rows if r["candidate_id"] == 0}
    if not baseline:
        return ""
    plots = []
    for cid in sorted({r["candidate_id"] for r in rows} - {0}):
        matches = {r["input_sha256"]: r for r in rows if r["candidate_id"] == cid}
        common = sorted(baseline.keys() & matches.keys())
        if not common:
            continue
        pairs = [(baseline[k], matches[k]) for k in common]
        gained = sum(not a["passed"] and b["passed"] for a, b in pairs)
        lost = sum(a["passed"] and not b["passed"] for a, b in pairs)
        failed = sum(not a["passed"] and not b["passed"] for a, b in pairs)
        fig, axes = plt.subplots(1, 2, figsize=(12, 5.8))
        for ax, key, metric, scale, limit in zip(axes, ("nrmse", "input_variation_rate"),
                                                ("NRMSE (%)", "动作变化率 (/s)"), (100., 1.), (5., 2.)):
            valid = [(a[key]*scale, b[key]*scale) for a, b in pairs if a[key] is not None and b[key] is not None]
            hi = max([limit] + [max(x, y) for x, y in valid]) * 1.05
            ax.plot([0, hi], [0, hi], color="#9faec0", lw=1)
            ax.axvline(limit, color="#ffab91", ls="--", lw=1)
            ax.axhline(limit, color="#ffab91", ls="--", lw=1)
            for x, y in valid:
                ax.scatter(x, y, color="#ff947b" if y > limit else "#55d9bf", s=22, alpha=.68)
            ax.set(xlim=(0, hi), ylim=(0, hi), aspect="equal", xlabel=f"R4  {metric}", ylabel=f"C{cid}  {metric}")
            ax.grid(alpha=.12)
        fig.suptitle(f"冻结后对照    /    {len(pairs)} 对输入，斜线下方表示候选的数值更低", fontsize=14)
        fig.tight_layout()
        plots.append(f"<p>按完整输入指纹配对。R4 与 C{cid} 共 {len(pairs)} 对，"
                     f"其中 {gained} 对从未通过转为通过，{lost} 对从通过转为未通过，{failed} 对均未通过。"
                     "缺失指标不绘点，全部记录仍参与逐条判定。</p>"
                     + save(fig, root, f"repair-fresh-c{cid}"))
    return "".join(plots)


def fresh_counterexamples(root, plan, rows):
    """Match the two arms by full input and index noise blocks by physical conditions."""
    baseline = {r["input_sha256"]: r for r in rows if not r["candidate_id"]}
    candidate = sorted((r for r in rows if r["candidate_id"]), key=lambda r: -r["nrmse"])
    if not baseline or len(candidate) != 268:
        return ""
    assert len(baseline) == 268 and set(baseline) == {r["input_sha256"] for r in candidate}
    blocks, violations = {}, []
    section, charts = [], []
    cid = candidate[0]["candidate_id"]
    for r in candidate:
        ref = baseline[r["input_sha256"]]
        index = r["case_index"]
        assert ref["case_index"] == index
        cfg = plan["cases"][index]["config"]
        d, seed = cfg["disturbance"], cfg["conditions"]["seed"]
        if r["family"].startswith("noise_retest_"):
            cell = (cfg["plant"]["mass_kg"], d["amplitude"], d["start_s"], d["pulse_width_s"])
            blocks.setdefault(cell, []).append((seed, ref, r))
        if r["passed"] and ref["passed"]:
            continue
        panel = dict(origin=f'新输入 {index}', description=describe(cfg), runs=[])
        for row, label in ((ref, "R4"), (r, f"C{cid}")):
            trace = root / row["trace_file"]
            if sha(trace) != row["trace_sha256"] or digest(read(trace.with_name("input.json"))) != r["input_sha256"]:
                raise ValueError(f"Altered counterexample {trace}")
            cuts = split_energy(trace, row, cfg)
            panel["runs"].append(dict(id=label, passed=row["passed"], nrmse=row["nrmse"],
                                      trace=row["trace_file"], variation=row["input_variation_rate"], **cuts))
        violations.append(panel)
        links = [link(row["trace_file"], number(row["nrmse"], ".5%")) for row in (ref, r)]
        spatial = panel["runs"][1]["squared_error_m2_s"]
        event = sum(spatial[2:4]) if d["amplitude"] else 0.
        recovery = spatial[-1] if d["amplitude"] else 0.
        status = "、".join(gates(r, False)) or "通过"
        section.append(f'<tr><td>#{index}　{describe(cfg)}</td><td>{links[0]}</td><td>{links[1]}</td>'
                       f'<td>{status}</td><td>{event/sum(spatial):.1%}</td><td>{recovery/sum(spatial):.1%}</td></tr>')
        if not r["passed"]:
            charts.append(trajectories(root, panel, cid))
    assert len(blocks) == 12
    matrix, groups = [], []
    for (mass, value, start, width), group in sorted(blocks.items()):
        assert sorted(seed for seed, _, _ in group) == list(range(281101, 281109))
        desc = f"{mass:g} kg · {value:+g} N · {start:g} s 起 · 持续 {width:g} s" if value else f"{mass:g} kg · 无扰动"
        cells, summary = [], dict(condition=desc)
        for j, name in ((1, "R4"), (2, f"C{cid}")):
            worst = max(group, key=lambda p: p[j]["nrmse"])[j]
            passes = sum(p[j]["passed"] for p in group)
            seeds = sorted(p[0] for p in group if not p[j]["passed"])
            summary[name] = dict(passes=passes, worst_nrmse=worst["nrmse"], failed_seeds=seeds)
            peak = link(worst["trace_file"], number(worst["nrmse"], ".5%"))
            cells.append(f'<td>{passes}/8</td><td>{peak}</td><td>{"、".join(map(str, seeds)) or "—"}</td>')
        matrix.append(f'<tr><td>{desc}</td>{"".join(cells)}</tr>')
        groups.append(summary)
    atomic_json(root/"fresh-counterexamples.json", dict(noise_blocks=groups, violations=violations))
    html = "<h2>冻结后出现的超标工况</h2><p>列出任一方案未通过的配对。点击误差值可查看对应轨迹。后两列是候选在各时段的平方误差占比。"
    html += link("fresh-counterexamples.json", "分段数据") + "</p>"
    html += table(f"工况 R4 C{cid} 候选判定 加载期间 撤载后", "".join(section)) if section else "<p>无超标工况。</p>"
    html += prefix_floor(root, candidate) + "".join(charts)
    html += "<h3>同一物理工况的八条噪声复测</h3><p>每一行共用同一组噪声，比例仅描述这批指定的边界输入。</p>"
    return html + table(f"物理工况 R4通过 最坏误差 未通过种子 C{cid}通过 最坏误差 未通过种子", "".join(matrix))


def prefix_floor(root, candidate):
    path = root/"prefix-floor.json"
    if not path.is_file():
        return ""
    cases = read(path)["cases"]
    if not cases:
        return ""
    expected = {r["case_index"]:r["trace_sha256"] for r in candidate if r["nrmse"] > .05}
    if {v["case_index"]:v["trace_sha256"] for v in cases} != expected:
        raise ValueError("Prefix analysis does not cover the current failed traces")
    fig, ax = plt.subplots(figsize=(11, 4.8))
    rows = []
    for i, item in enumerate(cases):
        first = item["first_above"]
        series = item["scores"][:16]
        ax.plot([s["offset_ms"] for s in series], [100*s["nrmse_floor"] for s in series],
                label=f'#{item["case_index"]}', color=COLORS[i % len(COLORS)], lw=2, marker="o", ms=4)
        point = f'{first["time_s"]:.2f} s　(+{first["offset_ms"]} ms)' if first else "未检出"
        rows.append(f'<tr><td>#{item["case_index"]}</td><td>{item["pulse_end_s"]:.2f} s</td>'
                    f'<td>{point}</td><td>{item["after_200ms"]["nrmse_floor"]:.5%}</td></tr>')
    ax.axhline(5., ls="--", lw=1.5, color="#ffab91")
    ax.grid(alpha=.15)
    ax.set(xlabel="从实际撤载到首次允许修改动作的时间 (ms)", ylabel="全窗 NRMSE 下界 (%)", xlim=(0,300))
    ax.legend(ncol=min(5, len(cases)), frameon=False)
    fig.tight_layout()
    return ("<h3>最晚何时必须改变动作</h3><p>固定此前的控制轨迹，之后允许任意 ±5 N 内的输入。"
            "按已知对象离线求随后 0.60 秒逐拍可达的位置区间，只计此前误差和区间到参考的最短距离。"
            "下界超过 5% 时，沿用此前动作已无法达标。更早改变动作能否达标仍需验证。"
            + link("prefix-floor.json", "逐拍下界") + "</p>" + save(fig, root, "repair-prefix-floor")
            + table("工况 撤载时刻 撤载后首次下界超标 撤载后200ms的下界", "".join(rows)))


def stage_report(root, phase, plan, rows, verified):
    long = phase == "long"
    field = "tail_max_error" if long else "nrmse"
    metric = "末10秒最大偏差(m)" if long else "NRMSE"
    fmt = ".6f" if long else ".5%"
    audit = {True: "独立复算通过", False: "复算未通过", None: "未提供独立复算"}[verified]
    if verified is not None:
        audit = link(f"{phase}/independent-raw-audit.json", audit)
    title = escape(STAGES.get(phase, phase))
    head = (f'<h3>{title}</h3><p>{len(rows)} / {plan["expected_runs"]} 条记录　{audit}　'
            f'{link(f"{phase}/plan.json", "实验计划")} · {link(f"{phase}/results.json", "逐条结果")}</p>')
    if long:
        head += ("<p>120 秒恢复只用末 10 秒最大绝对偏差 ≤ 0.01 m 判断尾段。"
                 "总通过数还要求执行、动作、截断、求解状态及残差合格。长时 NRMSE 不参与此项判定。</p>")
    summary, details = "", ""
    for cid in sorted({r["candidate_id"] for r in rows}):
        label = escape(plan.get("labels", {}).get(str(cid), ""))
        group = [r for r in rows if r["candidate_id"] == cid]
        group.sort(key=lambda r: -r[field] if r[field] is not None else -math.inf)
        scores = [r for r in group if r[field] is not None]
        worst = link(scores[0]["trace_file"], number(scores[0][field], fmt)) if scores else "—"
        if not long and any(r["passed"] != (not gates(r, False)) for r in group):
            raise ValueError(f"Disagreement on acceptance of C{cid} in {phase}")
        passed = sum(not gates(r, long) for r in group)
        recovery = ""
        if long:
            recovered = sum(r["status"] == "completed" and r[field] is not None and r[field] <= .01 for r in group)
            recovery = f'<td>{recovered}/{len(plan["cases"])}</td>'
        peaks = [max((v for v in vals if v is not None), default=None) for vals in (
            [r["input_variation_rate"] for r in group], [r["metrics"]["saturation_fraction"] for r in group],
            [r["bound_occupancy"] for r in group])]
        summary += (f'<tr><td>C{cid}　{label}</td>{recovery}<td class="{"good" if passed == len(plan["cases"]) else "bad"}">'
                    f'{passed}/{len(plan["cases"])}</td><td>{worst}</td><td>{number(peaks[0])}</td>'
                    f'<td>{number(peaks[1], ".3%")}</td><td>{number(peaks[2], ".3%")}</td></tr>')
        for r in group:
            reasons = gates(r, long)
            idx = r["case_index"]
            desc = describe(plan["cases"][idx]["config"])
            details += (f'<tr data-failed="{int(bool(reasons))}"><td>C{cid} / {idx}</td><td>{desc}</td>'
                        f'<td>{number(r[field], fmt)}</td><td>{number(r["input_variation_rate"])}</td>'
                        f'<td class="{"bad" if reasons else "good"}">{escape("、".join(reasons) or "通过")}</td>'
                        f'<td>{raw_links(root, r["trace_file"])}</td></tr>')
    columns = "尾段恢复 总通过" if long else "通过"
    return (head + table(f'方案 {columns} 最坏{metric} 最大动作(/s) 最大截断比例 最大触界占比', summary)
            + '<details><summary>查看全部轨迹及未通过项</summary>'
            + '<label>筛选记录 <input type="search" placeholder="质量、方案、种子"></label>　'
            + '<label><input type="checkbox"> 只看未通过</label>'
            + table(f'方案/编号 工况 {metric} 动作(/s) 结果 原始记录', details) + '</details>')


def receipt_summary(root):
    selection = root / "frozen/selection.json"
    receipt = root / "frozen/validation-receipt.json"
    if not selection.is_file():
        return ""
    evidence = link("frozen/selection.json", "冻结记录")
    if not receipt.is_file():
        return f"<p>{evidence}　尚未出具冻结后验收凭据。</p>"
    record = read(receipt)
    if record["frozen_selection_sha256"] != sha(selection):
        raise ValueError("Frozen selection changed after validation")
    for phase, expected in record["audit_sha256"].items():
        if expected != sha(root / phase / "independent-raw-audit.json"):
            raise ValueError(f"Audit changed after validation in {phase}")
    passed = record["finite_study_passed"]
    verdict = "通过本批有限验收" if passed else "未通过本批有限验收"
    evidence += "　" + link("frozen/validation-receipt.json", "验收凭据")
    body = ""
    for field, label in (("ordinary", "域内、角点与无扰动"), ("noise_retest", "原边界换噪声")):
        for row in sorted(record[field], key=lambda r: r["candidate_id"]):
            name = "R4" if row["candidate_id"] == 0 else f'C{row["candidate_id"]}'
            body += (f'<tr><td>{label}</td><td>{name}</td><td>{row["passes"]}/{row["cases"]}</td>'
                     f'<td>{number(row["worst_nrmse"], ".5%")}</td><td>{number(row["worst_variation"])}</td></tr>')
    return (f'<p><strong class="{"good" if passed else "bad"}">冻结候选{verdict}</strong>　{evidence}</p>'
            + table("新输入分组 方案 通过 最坏NRMSE 最大动作(/s)", body))


def persistence_comparison(root):
    """One-factor study against C12, separate from the primary historical R4 comparison."""
    previous = ROOT/"outputs/preview-repair-02"
    _, old, _ = load_runs(previous, previous/"regression")
    _, current, verified = load_runs(root, root/"regression")
    if not verified:
        return ""
    base = {r["input_sha256"]: r for r in old}
    if len(base) != len(current) or set(base) != {r["input_sha256"] for r in current}:
        raise ValueError("Different regression inputs")
    changed, repaired = [], []
    for r in current:
        ref = base[r["input_sha256"]]
        if ref["trace_sha256"] != r["trace_sha256"]:
            changed.append(dict(index=r["case_index"], before=ref["nrmse"], after=r["nrmse"],
                                input_sha256=r["input_sha256"], trace=r["trace_file"]))
        if not ref["passed"]:
            repaired.append((ref, r))
    wins = sum(r["after"] < r["before"] for r in changed)
    losses = sum(r["after"] > r["before"] for r in changed)
    atomic_json(root/"persistence.json", dict(pairs=len(current), identical=len(current)-len(changed),
                improved=wins, regressed=losses, changed=changed))
    result = ["<h2>持续负载的单项对照</h2>",
              f"<p>在 {len(current)} 条开发输入上比较 C12 和 C20。仅增加根据过去 45 拍扰动力估计调整脉宽先验的机制。"
              f"{len(current)-len(changed)} 条轨迹逐字节相同，{wins} 条误差下降，{losses} 条上升。"
              + link("persistence.json", "查看变化清单") + "</p>"]
    for ref, r in repaired:
        old_path = previous/ref["trace_file"]
        new_path = root/r["trace_file"]
        cfg = read(new_path.with_name("config.json"))
        if read(old_path.with_name("config.json")) != cfg:
            raise ValueError("Mismatch in matched development failure")
        d = cfg["disturbance"]
        start, end = d["start_s"], d["start_s"]+d["pulse_width_s"]
        fig, axes = plt.subplots(4, 1, figsize=(12, 8.5), sharex=True, height_ratios=(1.8, 1, 1, .8))
        for item, path, color, ls in ((ref, old_path, "#ffac83", "--"), (r, new_path, "#52dfc0", "-")):
            if sha(path) != item["trace_sha256"]:
                raise ValueError(f"Changed trajectory: {path}")
            t, y, u, load = columns(path, "time_s", "output", "applied_input", "disturbance")
            k, estimate, prior = columns(path.with_name("observer.csv"), "sample_index",
                                         "estimated_disturbance", "duration_log_odds_used")
            style = dict(color=color, ls=ls, lw=1.8, label=f'C{item["candidate_id"]}   {item["nrmse"]:.4%}')
            axes[0].plot(t, y, **style)
            axes[1].step(k*.02, estimate, where="post", **style)
            axes[2].step(t, u, where="post", **style)
            axes[3].step(k*.02, prior, where="post", **style)
        axes[0].axhline(.5, ls=":", color="#c5d5ec")
        axes[0].set_ylim(.34, .55)
        axes[1].step(t, load, where="post", ls=":", color="#c5d5ec")
        axes[3].set_ylim(3, 9)
        axes[3].set_yticks([4, 8])
        transition = np.flatnonzero(prior == 8.)
        transition = transition[transition >= 60]
        for ax, label in zip(axes, ("输出 (m)", "估计扰动 (N)", "控制力 (N)", "脉宽系数")):
            ax.set_ylabel(label)
            ax.axvspan(start, end, color="#d7b267", alpha=.10)
            ax.set_xlim(start-.2, end+.7)
            ax.grid(alpha=.13)
            if transition.size:
                ax.axvline(transition[0]*.02, color="#87b6ff", ls=":")
        axes[-1].set_xlabel("时间 (s)")
        fig.suptitle("轻载长脉冲    /    " + describe(cfg), x=.05, y=.985, ha="left", fontsize=14)
        fig.legend(*axes[0].get_legend_handles_labels(), loc="upper right", ncol=2, frameon=False)
        fig.tight_layout(rect=(0,0,1,.95))
        result.append(save(fig, root, f'repair-persistence-{r["case_index"]}'))
        result.append("<p>蓝色点线为候选提高长脉冲权重的时刻。白色点线为外部参考和实际负载。"
                      "两种方案在撤载前都短暂低估了扰动力。　"
                      + link(os.path.relpath(old_path, root), "C12 原轨迹") + "　" + link(r["trace_file"], "C20 原轨迹") + "</p>")
    return "".join(result)


PAGE = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>ControlStressLab · R4 反例复盘</title>
<style>
:root{color-scheme:dark}body{margin:0 auto;max-width:1200px;padding:3rem 4% 5rem;background:#0b111b;
color:#edf4ff;font:16px/1.75 'Microsoft YaHei',sans-serif;font-variant-numeric:tabular-nums}
a,.good{color:#55d9bf}a{text-underline-offset:4px}a:hover{color:white}.bad{color:#ffab91}
header{border-left:4px solid #55d9bf;padding-left:1.5rem}small{color:#55d9bf;letter-spacing:2px}
h1{font-size:clamp(1.8rem,4vw,2.8rem);margin:.2rem 0}h2{margin:2.6rem 0 .5rem;border-top:1px solid #314058;padding-top:1.2rem}
h3{font-size:1.1rem;margin:1.75rem 0 .6rem}p{color:#bdcada;margin:.5rem 0 1rem}img{width:100%;border-radius:10px}
.scroll{overflow:auto;max-height:62vh;border-radius:10px;background:#121e2e}
table{width:100%;border-collapse:collapse;white-space:nowrap;text-align:right;font-size:14px}
td,th{padding:9px 12px;border-bottom:1px solid #28374c}th{color:#d2ddea;background:#213147;position:sticky;top:0}
tr:hover{background:#192a41}td:first-child,th:first-child{text-align:left;white-space:normal;max-width:26em;min-width:5em}
summary{color:#85ccff;cursor:pointer;padding:.75em 0}
input,select{font:inherit;border-radius:6px;border:1px solid #44617b;background:#152138;padding:.25em .6em;max-width:100%;margin-bottom:1em}
@media print{.pair[hidden],details:not([open])>*{display:block}.scroll{max-height:none}body{font-size:10pt}img{break-inside:avoid}}
</style></head><body>"""

FILTERS = """<script>
const cases=document.getElementById('case');
function changeCase(){document.querySelectorAll('.pair').forEach((p,i)=>p.hidden=cases.value!=='' && i!==+cases.value)}
cases.addEventListener('change',changeCase);changeCase();
document.querySelectorAll('details').forEach(box=>{
  const search=box.querySelector('[type=search]'),only=box.querySelector('[type=checkbox]');
  box.addEventListener('input',()=>box.querySelectorAll('tbody tr').forEach(row=>{
    row.hidden=(only.checked && row.dataset.failed!=='1')||!row.textContent.toLowerCase().includes(search.value.trim().toLowerCase());
  }));
});
</script></body></html>"""


def main(root):
    plt.rcParams.update({"font.family": ["Microsoft YaHei", "DejaVu Sans"], "axes.unicode_minus": False,
                         "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#435167",
                         "figure.facecolor": "#121e2e", "axes.facecolor": "#121e2e", "text.color": "#ecf5ff",
                         "axes.labelcolor": "#ddeafd", "xtick.color": "#b9c8dc", "ytick.color": "#b9c8dc",
                         "grid.color": "#d3e5fd", "svg.hashsalt": "preview-repair"})
    sections, receipts = [], {}
    screen = ""
    shortlist = read(root / "shortlist.json") if (root / "shortlist.json").is_file() else None
    eligible = shortlist["eligible"] if shortlist else []
    for phase in STAGES:
        path = root / phase
        if not (path / "results.json").exists():
            continue
        plan, rows, verified = load_runs(root, path)
        receipts[phase] = dict(independent_audit=verified, expected=plan["expected_runs"], runs=len(rows),
                               plan_sha256=sha(path / "plan.json"), results_sha256=sha(path / "results.json"))
        if phase == "diagnosis":
            panels, shown = paired(root, plan, rows, eligible[0] if eligible else None)
            protocols = [link(os.path.relpath(ROOT / file, root), Path(file).stem)
                         for file, expected in plan.get("source_sha256", {}).items()
                         if file.startswith("docs/PREVIEW_REPAIR") and file.endswith(".md")
                         and (ROOT / file).is_file() and sha(ROOT / file) == expected]
        elif phase == "screen":
            screen = "<h2>小样与原方案的差异</h2>" + screen_plot(root, plan, rows)
        sections.append(stage_report(root, phase, plan, rows, verified))
        if phase == "regression" and shown == 20:
            screen += persistence_comparison(root)
        if phase == "fresh":
            sections.append(fresh_pairs(root, rows))
            if verified:
                sections.append(fresh_counterexamples(root, plan, rows))
    if "diagnosis" not in receipts:
        raise ValueError(f"No diagnosis results under {root}")
    overview = plot_energy(root, panels)
    details = "".join(comparison(root, p, shown) for p in panels)
    options = "".join(f'<option value="{i}">#{p["origin"]} · {p["description"]}</option>' for i, p in enumerate(panels))
    atomic_json(root / "analysis.json", dict(diagnostic_plot_candidate=shown, segments=SEGMENTS,
                no_load_segments=["启动", "其余"], limit_m2_s=SSE_LIMIT, phases=receipts, pairs=panels))
    caption = (f"曲线展示诊断组排名第一的 C{shown} 与原 R4。按未通过数、最坏误差、最坏动作及编号依次排序。"
               if shown is not None else "尚无完整的诊断组对照曲线。")
    outcome = ""
    if shortlist:
        if eligible:
            chosen = next(r for r in shortlist["combined"] if r["candidate_id"] == shown)
            caption = f'曲线展示诊断与小样共 {chosen["cases"]} 条合并排序后首个全通过候选 C{shown} 与原 R4。'
        result = "小样复核没有全通过的候选。" if not eligible else "小样复核通过的候选为 " + "、".join(f"C{i}" for i in eligible) + "。"
        outcome = f'<p><b>{result}</b>　{link("shortlist.json", "合并排序")}</p>'
    replay = link("replay.html", "逐拍回放") + "　" if (root / "replay.html").is_file() else ""
    (root / "report.html").write_text(PAGE + f"""
    <header><small>CONTROLSTRESSLAB　/　R4</small><h1>抗扰控制 · 反例复盘</h1>
    <p>同参考、同扰动、同测量噪声的闭环仿真。原补测反例和对照均为开发数据。</p>
    {replay}<a href="#phases">阶段结果</a>　<a href="#energy">误差分段</a>　<a href="#traces">轨迹对照</a>　<a href="analysis.json">分段数据</a></header>
    <h2 id="phases">阶段结果</h2>
    {receipt_summary(root)}
    {outcome}
    <p>{"　".join(protocols)}</p>
    <p>0.5–12 秒逐条检查 NRMSE ≤ 5%、动作变化率 ≤ 2/s、请求截断比例 ≤ 10%，并检查执行状态与求解残差。
    触界占比统计实际输入处于 ±5 N 的时间。120 秒恢复另查末 10 秒偏差 ≤ 0.01 m。
    最坏值可打开原始轨迹。独立复算与性能结果分别记录。</p>
    {''.join(sections)}
    {screen}
    <h2 id="energy">原补测工况的误差分段</h2>
    <p>以 5% NRMSE 对应的平方误差积分 {SSE_LIMIT*1e6:,.1f} mm²·s 为 100%。按原始参考与真实输出计算。
    颜色描述各时段贡献，红字表示某项要求未通过。无扰动对照仅区分启动和其余时段。</p>
    {overview}
    <h2 id="traces">逐条对照</h2>
    <p>{caption} 对照曲线仅解释已观察的反例。橙色虚线为原方案，绿色实线为候选。
    灰蓝底为预动作，棕色底为实际负载。点线标记目标、真实质量和实际扰动，后两者仅用于离线分析。</p>
    <p>下表各段单位为 mm²·s。启动段为 0.50–1.20 秒，负载从作用到首个可区分采样需一拍加测量延迟。
    差值为候选 NRMSE 减去同输入的 R4，负值表示误差下降。点击图片可查看矢量图。</p>
    <label for="case">原补测编号　</label><select id="case">{options}<option value="">显示全部</option></select>
    {details}""" + FILTERS, encoding="utf-8")
    print(root / "report.html")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", type=Path, default=ROOT / "outputs/preview-repair-01")
    main(parser.parse_args().root.resolve())
