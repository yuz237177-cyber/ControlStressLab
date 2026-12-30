"""Offline, paired C20 comparison for the onset-reserve study. Reads completed runs only."""

import argparse
from collections import defaultdict
import os
from pathlib import Path

import numpy as np

import report_preview_repair as ui
from study_preview_onset_reserve import BASE, C20, OUT, PEAKS, PROTOCOL, pool_cases


FRESH = (("常规", 0, 172), ("边界换噪声", 172, 268), ("相邻起点", 268, 292))
POLARITIES = (("负向", -1, "#52dfc0"), ("无扰动", 0, "#9dc2ff"), ("正向", 1, "#ffac83"))


def relative(path, root):
    return Path(os.path.relpath(path, root)).as_posix()


def load_stages(root):
    stages, receipts = {}, {}
    for name in ui.STAGES:
        path = root / name
        if not (path / "results.json").is_file():
            continue
        plan, rows, verified = ui.load_runs(root, path)
        ids = {r["candidate_id"] for r in plan["candidates"]}
        keys = {(cid, i) for cid in ids for i in range(len(plan["cases"]))}
        if (len(rows) != plan["expected_runs"] or keys != {(r["candidate_id"], r["case_index"]) for r in rows}
                or len(set(plan["input_sha256"])) != len(plan["cases"])):
            raise ValueError(f"Incomplete or duplicate inputs in {name}")
        for cfg, key in zip(plan["cases"], plan["input_sha256"]):
            if ui.digest(ui.input_payload(cfg["config"])) != key:
                raise ValueError(f"Invalid physical input fingerprint in {name}")
        stages[name] = plan, rows, verified
        receipts[name] = dict(independent_audit=verified, runs=len(rows), expected=plan["expected_runs"],
                              cases=len(plan["cases"]),
                              plan_sha256=ui.sha(path / "plan.json"), results_sha256=ui.sha(path / "results.json"))
        if verified is not None:
            receipts[name]["audit_sha256"] = ui.sha(path / "independent-raw-audit.json")
    if "diagnosis" not in stages:
        raise ValueError("No completed diagnosis to report")
    return stages, receipts


def selection(root, stages, receipts):
    shortlist = root / "shortlist.json"
    selection_path = root / "frozen/selection.json"
    receipt = selection_path.with_name("validation-receipt.json")
    available = defaultdict(list)
    for row in stages["diagnosis"][1]:
        available[row["candidate_id"]].append(row)
    chosen = min(available, key=lambda cid: ui.rank(available[cid]))
    label = "暂按诊断组排序展示"
    if shortlist.is_file():
        eligible = ui.read(shortlist)["eligible"]
        if eligible:
            chosen, label = eligible[0], "诊断与筛选合并首选"
        else:
            label = "合并后没有全通过的候选，暂展示诊断组"
    checks = []
    if selection_path.is_file():
        frozen = ui.read(selection_path)
        if frozen["chosen"]["candidate_id"] != chosen or frozen["baseline_sha256"] != ui.sha(BASE):
            raise ValueError("Inconsistent frozen selection or C20 baseline")
        for path, fingerprint in frozen["development_sha256"].items():
            if not (root / path).is_file() or ui.sha(root / path) != fingerprint:
                raise ValueError(f"Development file changed since freezing: {path}")
        for name in ("fresh", "long"):
            if name in stages and stages[name][0]["frozen_selection_sha256"] != ui.sha(selection_path):
                raise ValueError(f"Results for {name} belong to a different selection")
        label = "冻结候选"
        if (root / "prefix-checks.json").is_file():
            prefix = ui.read(root / "prefix-checks.json")
            checks.append(f'开发回归有 {prefix["reserve_applied"]} 条实际叠加余量，'
                          f'{prefix["identical"]} 条轨迹与 C20 完全相同。')
    verdict = None
    if receipt.is_file():
        record = ui.read(receipt)
        if record["frozen_selection_sha256"] != ui.sha(selection_path):
            raise ValueError("Frozen selection changed after validation")
        for phase in ("fresh", "long"):
            audit_hash = receipts[phase].get("audit_sha256")
            if audit_hash and record["audit_sha256"][phase] != audit_hash:
                raise ValueError(f"Audit changed after validation in {phase}")
        verdict = record["finite_study_passed"]
        checks.append(f'冻结后短时输入有 {record["reserve_applied"]} 条实际叠加余量，'
                      f'{record["identical"]} 条轨迹与 C20 完全相同。')
        for name, count in (("regression", 1132), ("fresh", 292), ("long", 12)):
            current = [r for r in stages[name][1] if r["candidate_id"] == chosen]
            if len(current) != count or (verdict and any(ui.gates(r, name == "long") for r in current)):
                raise ValueError(f"Receipt disagrees with {name}")
    status = {None: "尚无冻结后验收凭据", True: "通过本批有限仿真验收", False: "未通过本批有限仿真验收"}[verdict]
    unverified = [ui.STAGES[k] for k, info in receipts.items() if info["independent_audit"] is not True]
    if unverified:
        if verdict:
            verdict = None
            status = "凭据记载通过，当前复算记录不全，暂不确认验收"
        status += "　以下阶段尚缺通过的独立复算记录 " + "、".join(unverified)
    links = [(PROTOCOL, "实验协议"), (BASE, "C20 冻结记录"), (shortlist, "合并排序"),
             (root / "prefix-checks.json", "决策前轨迹核对"),
             (selection_path, "本轮冻结记录"), (receipt, "验收凭据"), (root / "replay.html", "逐拍回放")]
    links = "　".join(ui.link(relative(p, root), s) for p, s in links if p.is_file())
    cls = "good" if verdict and not unverified else "bad"
    evidence = f'<p>{label} C{chosen}　<b class="{cls}">{status}</b></p><p>{links}</p>'
    if checks:
        evidence += "<p>" + "".join(checks) + "</p>"
    return chosen, verdict, evidence


def match_inputs(root, stages):
    """Use the audited archive for development and only the contemporary C20 for fresh pairs."""
    history = {r["input_sha256"]: (r, c["config"]) for r, c in pool_cases()}
    comparisons = {}
    seen = set(history)
    for phase, (plan, rows, _) in stages.items():
        keys = set(plan["input_sha256"])
        if phase in ("fresh", "long"):
            if keys & seen:
                raise ValueError(f"Observed inputs reused in {phase}")
            seen |= keys
        if phase == "long":
            continue
        if phase == "regression" and keys != history.keys():
            raise ValueError("Incomplete development regression")
        base = history
        if phase == "fresh":
            base = {r["input_sha256"]: (r, plan["cases"][r["case_index"]]["config"])
                    for r in rows if r["candidate_id"] == 20}
            if len(base) != 292:
                raise ValueError("Missing paired C20 runs in fresh validation")
        pairs = defaultdict(list)
        for r in sorted(rows, key=lambda row: (row["candidate_id"], row["case_index"])):
            if r["candidate_id"] == 20:
                continue
            old, cfg = base[r["input_sha256"]]
            if cfg != plan["cases"][r["case_index"]]["config"]:
                raise ValueError(f"Configuration differs from C20 for {r['trace_file']}")
            prev = old if phase == "fresh" else dict(old, trace_file=relative(C20 / old["trace_file"], root))
            pairs[r["candidate_id"]].append((prev, r, cfg))
        comparisons[phase] = pairs
    if "screen" in comparisons:
        merged = {cid: comparisons["diagnosis"][cid] + group for cid, group in comparisons["screen"].items()}
        for group in merged.values():
            if len(group) != len({r["input_sha256"] for _, r, _ in group}):
                raise ValueError("Diagnosis and screening must use distinct inputs")
        comparisons["combined"] = merged
    return comparisons


def delta(old, row, field):
    if old[field] is None or row[field] is None:
        return None
    return row[field] - old[field]


def stats(group):
    def summary(rows):
        errors = [r["nrmse"] for r in rows if r["nrmse"] is not None]
        return dict(passed=sum(r["passed"] for r in rows),
                    mean_nrmse=sum(errors)/len(rows) if len(errors)==len(rows) else None,
                    worst_nrmse=max(errors, default=None),
                    worst_variation=max((r["input_variation_rate"] for r in rows
                                         if r["input_variation_rate"] is not None), default=None))

    old, new, _ = zip(*group)
    diffs = [delta(a, b, "nrmse") for a, b, _ in group]
    values = [d for d in diffs if d is not None]
    losses = sum(d > 0 for d in values)
    gains = sum(d < 0 for d in values)
    return dict(cases=len(group), baseline=summary(old), candidate=summary(new),
                improved=gains, worsened=losses, unchanged=len(values)-gains-losses, missing=len(group)-len(values),
                repaired=sum(not a["passed"] and b["passed"] for a, b, _ in group),
                new_failures=sum(a["passed"] and not b["passed"] for a, b, _ in group))


def compare_table(groups, data):
    rows = ""
    for label, group in groups:
        if not group:
            continue
        info = stats(group)
        data[label] = info
        a, b = info["baseline"], info["candidate"]
        cls = "good" if b["passed"] == len(group) else "bad"
        rows += (f'<tr><td>{label}</td><td>{len(group)}</td><td class="{cls}">{a["passed"]} → {b["passed"]}</td>'
                 f'<td>{ui.number(a["mean_nrmse"],".5%")} → {ui.number(b["mean_nrmse"],".5%")}</td>'
                 f'<td>{ui.number(a["worst_nrmse"],".5%")} → {ui.number(b["worst_nrmse"],".5%")}</td>'
                 f'<td>{ui.number(a["worst_variation"])} → {ui.number(b["worst_variation"])}</td>'
                 f'<td>{info["improved"]} / {info["unchanged"]} / {info["worsened"]} / {info["missing"]}</td>'
                 f'<td>{info["repaired"]} / {info["new_failures"]}</td></tr>')
    return ui.table("工况 条数 通过 平均NRMSE 最坏NRMSE 最大动作(/s) 误差降/平/升/缺 修复/新增失败", rows)


def polarity_groups(group):
    for label, sign, _ in POLARITIES:
        yield label, [item for item in group if np.sign(item[2]["disturbance"]["amplitude"]) == sign]


def plot_deltas(dest, name, title, group, cid):
    fig, axes = ui.plt.subplots(1, 2, figsize=(13, 4.3), layout="constrained")
    for ax, field, unit, scale in zip(axes, ("nrmse", "input_variation_rate"),
                                       ("NRMSE 变化 / 百分点", "动作变化率之差 / 每秒"), (100, 1)):
        ax.axhline(0, color="#dee7f5", lw=.8)
        ax.grid(alpha=.12)
        for (label, subset), (_, _, color) in zip(polarity_groups(group), POLARITIES):
            points = [(100*a["nrmse"], scale*diff) for a, b, _ in subset if a["nrmse"] is not None
                      and (diff := delta(a, b, field)) is not None]
            if points:
                ax.scatter(*zip(*points), c=color, s=20, alpha=.68, edgecolors="none", label=f"{label}  {len(points)}")
        ax.set_xlabel("C20 整窗 NRMSE / %")
        ax.set_ylabel(unit)
        ax.legend(loc="lower center", bbox_to_anchor=(.5, 1), ncol=3, frameon=False, fontsize=9)
    fig.suptitle(f"{title}    /    C{cid} 减 C20，同输入逐条比较", fontsize=14)
    return ui.save(fig, dest, f"reserve-{name}")


def paired_details(root, group, cid):
    def order(pair):
        diff = delta(*pair[:2], "nrmse")
        return pair[1]["passed"], -diff if diff is not None else -np.inf

    rows = []
    for a, b, cfg in sorted(group, key=order):
        change = delta(a, b, "nrmse")
        error = ui.number(100*change if change is not None else None, "+.5f")
        variation = ui.number(delta(a, b, "input_variation_rate"), "+.5f")
        result = ui.escape("、".join(ui.gates(b, False)) or "通过")
        baseline = ui.raw_links(root, a["trace_file"])
        current = ui.link(b["trace_file"], ui.number(b["nrmse"], ".5%"))
        rows.append(f'<tr data-failed="{int(not b["passed"])}"><td>{ui.describe(cfg)}</td>'
                    f'<td>{b["input_sha256"][:12]}</td><td>{ui.number(a["nrmse"], ".5%")} → {current}</td>'
                    f'<td>{error}</td><td>{variation}</td><td>{result}</td><td>{baseline}</td></tr>')
    return (f'<details><summary>查看全部 {len(group)} 对同输入结果与 C20 原始记录</summary>'
            '<label>筛选记录 <input type="search" placeholder="质量、种子、输入指纹前缀"></label>　'
            f'<label><input type="checkbox"> 只看 C{cid} 未通过</label>'
            + ui.table(f'工况 输入指纹 NRMSE 差值(百分点) 动作差(/s) C{cid}结果 C20原始记录', "".join(rows))
            + '</details>')


def nearby_figure(dest, group, cid):
    fig, axes = ui.plt.subplots(2,2,figsize=(13,7.4),layout="constrained",sharey=True)
    mass_width = sorted({(c["plant"]["mass_kg"],c["disturbance"]["pulse_width_s"]) for a,b,c in group})
    assert len(mass_width)==4 and len(group)==24
    for ax,(m,width) in zip(axes.flat,mass_width):
        subset = sorted((c["conditions"]["seed"],c["disturbance"]["start_s"],a["nrmse"],b["nrmse"])
                        for a,b,c in group if c["plant"]["mass_kg"]==m and c["disturbance"]["pulse_width_s"]==width)
        assert len(subset)==6
        x = np.arange(6)
        ax.set_xticks(x, [f"{s:.2f} s\n{seed}" for seed,s,_,_ in subset],fontsize=9)
        ax.axhline(5.,color="#ff8789",ls="--",lw=1.1)
        ax.axvline(2.5,color="#617690",lw=.7)
        ax.grid(axis="y",alpha=.14)
        for i,(_,_,a,b) in enumerate(subset):
            ax.plot([i-.08,i+.08],[100*a,100*b],color="#a2b7d5",lw=1,zorder=1)
        ax.scatter(x-.08,[100*a for _,_,a,b in subset],color="#ffac83",marker="s",s=40,label="C20")
        ax.scatter(x+.08,[100*b for _,_,a,b in subset],color="#52dfc0",s=45,label=f"C{cid}")
        ax.set_title(f"{m:g} kg　 /　脉宽 {width:.2f} s",fontsize=12)
        ax.set_ylabel("NRMSE / %")
        ax.set_xlim(-.45,5.45)
    axes[0,0].legend(loc="lower right",ncol=2,fontsize=9)
    fig.suptitle("起点移动检查    /    −2 N，0.10 秒延迟，横轴为加载时刻与噪声种子，红线为 5% 门槛",fontsize=14)
    return ui.save(fig,dest,"reserve-nearby")


def tradeoffs(root, dest, comparisons, cid, data):
    phase = "combined" if "combined" in comparisons else "diagnosis"
    ranked = sorted(comparisons[phase].items(), key=lambda item: ui.rank([r for _, r, _ in item[1]]))
    merged = [(f"C{i} · {PEAKS[i]*1000:g} mm", group) for i, group in ranked]
    heading = "诊断与筛选合并排序" if phase == "combined" else "诊断排序，等待筛选"
    html = f"""<h2 id="trade">{heading}</h2>
    <p>按合并最坏误差、最大动作变化率、编号依次排序，只有逐条通过的候选可以进入全量回归。
    均值对每条工况等权，受边界样本占比影响，仅用来描述这一批数据。
    箭头从 C20 指向候选，最坏值可能来自组内不同输入。误差变化按同一输入的未舍入数值计数。
    修复和新增失败按所有门槛联合判定。</p>"""
    html += compare_table(merged, data.setdefault("candidates", {}))
    for name, title in ((phase, "合并筛选" if phase == "combined" else "诊断"), ("regression", "全部开发回归"),
                        ("fresh", "冻结后新输入")):
        if cid not in comparisons.get(name, {}):
            continue
        group = comparisons[name][cid]
        parts = [("全部", group)]
        if name == "fresh":
            html += ("<h2 id='fresh'>冻结后新输入</h2><p>常规组含 128 条域内、32 条角点和 12 条无扰动输入。"
                     "另有 96 条边界换噪声复测和 24 条相邻起点检查。后者固定 −2 N 和 0.10 秒延迟。</p>")
            parts += [(label, [pair for pair in group if lo <= pair[1]["case_index"] < hi])
                      for label, lo, hi in FRESH]
            nearby = parts[-1][1]
            parts += [(f"起点 {start:.2f} s", [pair for pair in nearby
                                           if pair[2]["disturbance"]["start_s"] == start])
                      for start in (7.2, 7.5, 7.7)]
        parts.extend(polarity_groups(group))
        html += f"<h3>{title} · C20 → C{cid}</h3><p>按扰动方向另列的三组与上方分组重叠。图中低于零表示对应指标下降。</p>"
        html += compare_table(parts, data.setdefault(name, {})) + plot_deltas(dest, name, title, group, cid)
        if name=="fresh":
            html += nearby_figure(dest,nearby,cid)
        extremes = ""
        for label, subset in polarity_groups(group):
            scored = [(a, b, cfg) for a, b, cfg in subset if delta(a, b, "nrmse") is not None]
            if not scored:
                continue
            for what, selector in (("降幅最大", min), ("升幅最大", max)):
                a, b, cfg = selector(scored, key=lambda item: delta(*item[:2], "nrmse"))
                diff = delta(a, b, "nrmse")
                if (selector is min and diff >= 0) or (selector is max and diff <= 0):
                    continue
                before = ui.link(a["trace_file"], format(a["nrmse"], ".5%"))
                after = ui.link(b["trace_file"], format(b["nrmse"], ".5%"))
                variation = ui.number(delta(a, b, "input_variation_rate"), "+.5f")
                extremes += (f'<tr><td>{label} · {what}</td><td>{ui.describe(cfg)}</td><td>{before} → {after}</td>'
                             f'<td>{100*diff:+.5f}</td><td>{variation}</td></tr>')
        if extremes:
            html += ui.table("同输入极值 工况 NRMSE 差值(百分点) 动作差(/s)", extremes)
        html += paired_details(root, group, cid)
    return html


def plot_trajectory(root, dest, panel, cfg, cid):
    fig, axes = ui.plt.subplots(4, 1, figsize=(13, 7.6), sharex=True, layout="constrained",
                                height_ratios=(.9, 1.3, 1.1, .9))
    pulse = cfg["disturbance"]
    start = pulse["start_s"]
    end = start + pulse["pulse_width_s"]
    for ax in axes:
        ax.axvspan(start, end, color="#ffae80", alpha=.10)
        ax.axvspan(7.48, 8.76, color="#72bfff", alpha=.07)
        ax.grid(alpha=.12)
    for run, color, style in ((panel["runs"][0], "#ffac83", "--"),
                              (next(item for item in panel["runs"] if item["id"] == f"C{cid}"), "#52dfc0", "-")):
        path = root / run["trace"]
        old = run["id"] == "C20"
        t, ref, y, u, load = ui.columns(path, "time_s", "reference", "output", "applied_input", "disturbance")
        observer = path.with_name("observer.csv")
        k, offset, estimate = ui.columns(observer, "sample_index", "internal_target" if old else "effective_target",
                                         "estimated_disturbance")
        if not np.array_equal(k, np.arange(len(t)-1)):
            raise ValueError(f"Unexpected observer time base at {path}")
        run["observer_sha256"] = ui.sha(observer)
        line = dict(color=color, ls=style, lw=1.6, label=run["id"])
        window = (t >= 5.60) & (t <= max(10, end+1.1)+.02)
        logged = window[:-1]
        axes[0].plot(t[:-1][logged], (offset-ref[:-1])[logged]*1000, **line)
        axes[1].plot(t[window], (y-ref)[window]*1000, **line)
        axes[2].step(t[window], u[window], where="post", **line)
        axes[3].step(t[:-1][logged], estimate[logged], where="post", **line)
    axes[1].axhline(0, color="#e0ecff", lw=1, ls=":")
    axes[2].axhline(5, color="#e0ecff", lw=1, ls=":")
    axes[3].step(t, load, where="post", color="#e0ecff", lw=1.4, ls=":", label="实际扰动")
    for ax, ylabel in zip(axes, ("内部目标偏移 / mm", "输出偏差 / mm", "实际控制力 / N", "扰动力估计 / N")):
        ax.set_ylabel(ylabel)
        ax.set_xlim(5.65, max(10, end+1.1))
        ax.axvline(5.88, ls=":", color="#9dc2ff", lw=1)
        ax.legend(loc="best", ncol=3, fontsize=9, framealpha=.8)
    axes[-1].set_xlabel("时间 / s")
    fresh = panel.get("phase") == "fresh"
    title = "新验收" if fresh else "原反例"
    name = "fresh" if fresh else "case"
    fig.suptitle(f'{title} #{panel["origin"]}    /    {panel["description"]}', fontsize=13)
    return ui.save(fig, dest, f'reserve-{name}-{panel["origin"]}')


def validation_misses(root, dest, comparisons, cid, panels):
    """Keep fresh violations visible even if the original counterexamples were repaired."""
    pairs = comparisons.get("fresh", {}).get(cid, [])
    failures = sorted((p for p in pairs if not p[1]["passed"]), key=lambda p: -p[1]["nrmse"])
    if not failures:
        return ""
    html = (f'<h2 id="misses">冻结后仍未通过的 {len(failures)} 条工况</h2>'
            '<p>以下为冻结后的新输入，按候选误差从高到低排列。两行均按原参考分段，单位为 mm²·s。'
            '蓝底为预留时段，棕底为真实加载时段。分段差异用于定位误差，不能单独证明因果关系。</p>')
    bounds = {}
    if (root/"shared-prefix.json").is_file():
        shared = ui.read(root/"shared-prefix.json")
        rows = ""
        for p in shared["pairs"]:
            samples = {s["time_s"]:s for s in p["samples"]}
            last,first = p["last_relaxed_feasible"],p["first_infeasible"]
            upper = f'{last:.2f} s　{samples[last]["upper"]:.5%}' if last is not None else "—"
            lower = f'{first:.2f} s　{samples[first]["lower"]:.5%}' if first is not None else "—"
            rows += (f'<tr><td>C{p["candidate_id"]}</td><td>#{p["cases"][0]} / #{p["cases"][1]}</td>'
                     f'<td>{p["first_distinguishable_s"]:.2f} s</td><td>{upper}</td><td>{lower}</td></tr>')
        if rows:
            html += ('<h3>最迟何时还可能补救</h3><p>对新超标涉及的相邻起点工况，短、长脉冲在可辨前必须执行相同动作。'
                     '保留给定时刻前已执行的控制，离线使用真实质量、脉冲起点及幅值，允许以后任取 ±5 N。'
                     '表中给出所检时刻中最后一组低于门槛的可行上界，以及首次超过门槛的下界。'
                     '该放宽问题忽略动作变化率与估计困难，低于门槛只表明理想控制仍有机会。</p>'
                     +ui.table("方案 工况 首次可辨 最晚可行·上界 首次不可行·下界", rows)
                     +'<p>上界来自可行力序列重放，下界来自平方误差加权和的切平面。'
                     '部分数值求解以 AlmostSolved 结束，表中采用独立计算的上下界。'
                     '<a href="shared-prefix.json">逐时刻数据及求解状态</a></p>')
    if (root/"prefix-floor.json").is_file():
        bounds = {(r["candidate_id"],r["case_index"]):r for r in ui.read(root/"prefix-floor.json")["cases"]}
        html += ('<p><a href="prefix-floor.json">保留此前控制动作时的误差下界</a>。离线使用已记录的扰动，'
                 '从给定时刻起容许任意 ±5 N 动作，对最多 0.60 秒内每一拍分别取最有利的位置，'
                 '其余未来误差按零计算。下界只对特定动作历史有效。</p>')
    for base, candidate, cfg in failures:
        index = candidate["case_index"]
        panel = dict(origin=index, phase="fresh", description=ui.describe(cfg),
                     input_sha256=candidate["input_sha256"], runs=[])
        rows = ""
        for row in (base, candidate):
            path = root/row["trace_file"]
            if ui.sha(path)!=row["trace_sha256"] or ui.digest(ui.read(path.with_name("input.json")))!=panel["input_sha256"]:
                raise ValueError(f"Invalid fresh trajectory {path}")
            run = dict(id=f'C{row["candidate_id"]}', trace=row["trace_file"], passed=row["passed"],
                       nrmse=row["nrmse"], variation=row["input_variation_rate"])
            if row["status"]=="completed" and row["nrmse"] is not None:
                run.update(ui.split_energy(path,row,cfg))
            panel["runs"].append(run)
            values = run.get("squared_error_m2_s", [])
            cells = "".join(f"<td>{v*1e6:,.1f}</td>" for v in values)
            cls = "good" if row["passed"] else "bad"
            rows += (f'<tr><td>{run["id"]}</td><td class="{cls}">{ui.number(row["nrmse"],".5%")}</td>'
                     f'{cells}<td>{ui.raw_links(root,row["trace_file"])}</td></tr>')
        html += f'<h3>新验收 #{index}　{panel["description"]}</h3>'
        bound = bounds.get((cid,index))
        if bound and bound["first_above"]:
            point=bound["first_above"]
            html += (f'<p>保留 {point["time_s"]:.2f} 秒前的动作，即使此后按最乐观的可达区间计算，'
                     f'整窗误差也至少为 {point["nrmse_floor"]:.5%}。实际撤载时刻为 {bound["end_s"]:.2f} 秒。</p>')
        segments = ui.SEGMENTS if cfg["disturbance"]["amplitude"] else ["启动", "其余"]
        html += ui.table(f'方案 NRMSE {" ".join(segments)} 原始记录',rows)
        if all("bounds_s" in run for run in panel["runs"]):
            html += plot_trajectory(root,dest,panel,cfg,cid)
        panels.append(panel)
    return html


def counterexamples(root, dest, groups, shown, panels):
    """Preserve C20's original fresh case number, not the new diagnosis index."""
    by_input = defaultdict(list)
    for group in groups.values():
        for old, row, cfg in group:
            by_input[old["input_sha256"]].append((old, row, cfg))
    failures = [rows for rows in by_input.values() if not rows[0][0]["passed"]]
    if len(failures) != 4:
        raise ValueError("Expected the original four counterexamples")
    options, cards, paired_rows = "", "", ""
    for idx, matches in enumerate(failures):
        old, _, cfg = matches[0]
        key, origin = old["input_sha256"], old["case_index"]
        panel = dict(origin=origin, description=ui.describe(cfg), input_sha256=key, runs=[])
        panels.append(panel)
        detail = ""
        for row in [old] + [item[1] for item in matches]:
            path = root / row["trace_file"]
            if ui.sha(path) != row["trace_sha256"] or ui.digest(ui.read(path.with_name("input.json"))) != key:
                raise ValueError(f"Input or trajectory changed at {path}")
            run = dict(id=f'C{row["candidate_id"]}', passed=row["passed"], nrmse=row["nrmse"],
                       variation=row["input_variation_rate"], trace=row["trace_file"])
            panel["runs"].append(run)
            if row["status"] == "completed" and row["nrmse"] is not None:
                run.update(ui.split_energy(path, row, cfg))
                run["delta_nrmse_points"] = 100*delta(old, row, "nrmse")
            cells = "".join(f"<td>{ui.number(v*1e6, ',.1f') if v is not None else '—'}</td>"
                            for v in run.get("squared_error_m2_s", [None]*5))
            cls = "good" if row["passed"] else "bad"
            detail += (f'<tr><td>{run["id"]}</td><td class="{cls}">{ui.number(row["nrmse"], ".5%")}</td>'
                       f'<td>{ui.number(run.get("delta_nrmse_points"), "+.5f")}</td>{cells}'
                       f'<td>{ui.number(run["variation"])}</td><td>{ui.raw_links(root, run["trace"])}</td></tr>')
        options += f'<option value="{idx}">#{origin}　{panel["description"]}</option>'
        chosen = next(r for r in panel["runs"] if r["id"] == f"C{shown}")
        curve = plot_trajectory(root, dest, panel, cfg, shown) if "bounds_s" in chosen else ""
        cards += (f'<section class="pair"><h3>#{origin}　{panel["description"]}</h3>{curve}'
                  + ui.table(f'方案 NRMSE 差值(百分点) {" ".join(ui.SEGMENTS)} 动作(/s) 原始记录', detail) + '</section>')
        for a, b, config in groups[shown]:
            d = config["disturbance"]
            if (config["plant"] != cfg["plant"] or config["conditions"] != cfg["conditions"] or
                    any(d[k] != cfg["disturbance"][k] for k in ("start_s", "amplitude"))):
                continue
            before = ui.link(a["trace_file"], ui.number(a["nrmse"], ".5%"))
            after = ui.link(b["trace_file"], ui.number(b["nrmse"], ".5%"))
            label = "原反例" if a["input_sha256"] == key else "另一脉宽"
            paired_rows += (f'<tr><td>#{origin} · {label}</td><td>{d["pulse_width_s"]:.2f}</td>'
                            f'<td>{before} → {after}</td><td>{ui.number(a["input_variation_rate"])} → '
                            f'{ui.number(b["input_variation_rate"])}</td></tr>')
    return f"""
    <h2 id="cases">四条原反例 · C20 → C{shown}</h2>
    <p>编号沿用 C20 上轮冻结后测试集。每个反例配有同质量、同噪声、同起点的另一脉宽对照。点击数值打开轨迹。</p>
    {ui.table("配对 脉宽(s) NRMSE 动作(/s)", paired_rows)}
    <p>图中 100% 对应 5% NRMSE 的平方误差积分限额 {ui.SSE_LIMIT*1e6:,.1f} mm²·s。各段按外部参考与真实输出计算。
    启动段为 0.50–1.20 秒。扰动到达后，测量需经过一拍及传输延迟才能反映变化。表内各段单位为 mm²·s。</p>
    {ui.plot_energy(dest, panels)}
    <p>下图展示 5.88 秒决策前后。蓝底标出内部目标抬升区间，棕底为真实负载时段。内部目标与实际输出均减去外部参考。
    点线标出零偏差、5 N 上限和离线记录的真实扰动。动作使用执行器实际输出。点击图片查看矢量图。</p>
    <label for="case">定位原反例　</label><select id="case">{options}<option value="">显示全部</option></select>
    {cards}"""


def recovery(dest, stages):
    if "long" not in stages:
        return ""
    rows = sorted(stages["long"][1], key=lambda r: r["case_index"])
    fig, ax = ui.plt.subplots(figsize=(12, 3.3), layout="constrained")
    ax.axhline(10, color="#ffac83", lw=1.5, ls="--", label="末段上限 10 mm")
    for i, row in enumerate(rows):
        error = row["tail_max_error"]
        color = "#ffac83" if ui.gates(row, True) else "#52dfc0"
        if error is not None:
            ax.bar(i, 1000*error, width=.6, color=color)
        label = f"{1000*error:.2f}" if error is not None else "缺失"
        ax.text(i, 1000*(error or 0)+.18, label, ha="center", color=color)
    ax.set_xticks(range(len(rows)), [f'#{r["case_index"]}' for r in rows])
    top = max((1000*(r["tail_max_error"] or 0) for r in rows), default=0.)
    ax.set_ylim(0, max(12, 1.2*top))
    ax.set_ylabel("末 10 秒最大绝对偏差 / mm")
    ax.legend(loc="upper left")
    ax.grid(axis="y", alpha=.12)
    return ("<h2>120 秒长时恢复</h2><p>绿色为全部门槛通过，橙色为有要求未满足。详细原因见下方记录。</p>"
            + ui.save(fig, dest, "reserve-recovery"))


def main(root, dest=None):
    dest = dest or root
    ui.plt.rcParams.update({"font.family": ["Microsoft YaHei", "DejaVu Sans"], "axes.unicode_minus": False,
                            "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#435167",
                            "figure.facecolor": "#121e2e", "axes.facecolor": "#121e2e", "text.color": "#ecf5ff",
                            "axes.labelcolor": "#ddeafd", "xtick.color": "#b9c8dc", "ytick.color": "#b9c8dc",
                            "grid.color": "#d3e5fd", "svg.hashsalt": "preview-onset-reserve"})
    stages, receipts = load_stages(root)
    cid, verdict, evidence = selection(root, stages, receipts)
    comparisons = match_inputs(root, stages)
    sections = [ui.stage_report(root, name, *stage) for name, stage in stages.items()]
    panels, paired_stats = [], {}
    cards = counterexamples(root, dest, comparisons["diagnosis"], cid, panels)
    results = tradeoffs(root, dest, comparisons, cid, paired_stats)
    misses = validation_misses(root, dest, comparisons, cid, panels)
    long = recovery(dest, stages)
    missing = [title for name, title in ui.STAGES.items() if name not in stages]
    pending = "尚未出具完整结果的阶段有 " + "、".join(missing) + "。" if missing else ""
    level = "combined" if "combined" in paired_stats else "diagnosis"
    info = paired_stats[level]["全部"]
    overview = (f'{"诊断与筛选合计" if level == "combined" else "诊断组"} {info["cases"]} 条，'
                f'C20 → C{cid} 通过数由 {info["baseline"]["passed"]} 变为 {info["candidate"]["passed"]}，'
                f'{info["improved"]} 条误差下降，{info["worsened"]} 条升高。')
    for name in ("regression", "fresh"):
        if name in paired_stats:
            info = paired_stats[name]["全部"]
            new = info["candidate"]
            overview += (f'{ui.STAGES[name]}通过 {new["passed"]}/{info["cases"]}，'
                         f'最坏 NRMSE {ui.number(new["worst_nrmse"], ".5%")}。')
    if "long" in stages:
        rows = stages["long"][1]
        overview += f"长时综合通过 {sum(not ui.gates(r, True) for r in rows)}/{len(rows)}。"
    fresh = '<a href="#fresh">新输入</a>　' if "fresh" in paired_stats else ""
    if misses:
        fresh += '<a href="#misses">新超标明细</a>　'
    ui.atomic_json(dest / "analysis.json", dict(diagnostic_plot_candidate=cid, finite_study_passed=verdict,
                   phases=receipts, pairs=panels, segments=ui.SEGMENTS, limit_m2_s=ui.SSE_LIMIT,
                   paired_stats=paired_stats))
    page = ui.PAGE.replace("R4 反例复盘", "C20 位移余量复盘")
    (dest / "report.html").write_text(page + f"""
    <header><small>CONTROLSTRESSLAB　/　PREVIEW 05</small><h1>抗扰控制 · 末段位移余量</h1>
    {evidence}<p>{overview}{pending}</p>
    <a href="#cases">四条原反例</a>　<a href="#trade">误差与动作</a>　{fresh}<a href="#phases">阶段与原始数据</a>　
    <a href="analysis.json">图表数据</a></header>
    <h2>为什么提前留出位移</h2>
    <p>C20 曾通过 864 条回归，随后在 268 条新输入中有 4 条未通过。两批短时输入合计 1,132 条，现均计入开发。
    当负向 2 N 载荷使平衡力升至 4 N，5 N 上限仅余 1 N 向上纠偏空间。本轮利用单脉冲起点不晚于 7.80 秒这一任务先验。</p>
    <p>控制器在 5.88 秒仅判断一次。若此前 294 拍尚未出现连续 10 拍估计扰动绝对值 ≥ 0.75 N，则在原内部目标
    上增加余弦形位移，7.48 秒开始，8.12 秒达峰，8.76 秒结束。C{cid} 峰值为 {PEAKS[cid]*1000:g} mm
    乘以（测量延迟 / 0.10 秒）²。沿用 4 mm 内偏置，评分窗口内的外部目标保持为 0.5 m。
    允许参考预见，控制器无法读取真实扰动。无负载和正向负载也可能触发预留，需要检查额外代价。</p>
    {misses}{cards}{results}{long}
    <h2 id="phases">阶段结果与原始记录</h2>
    <p>闭环仿真采用 ±5 N 限幅，测量延迟 ≤ 0.10 秒，测量噪声标准差 0.005 m。
    0.50–12 秒按每条 NRMSE ≤ 5%、动作变化率 ≤ 2/s、请求截断比例 ≤ 10%、执行完整、求解成功及残差 ≤ 10⁻⁷ 联合判定。
    触界占比记录执行器达到限幅的时间比例。长时恢复单独判断。独立复算只检查记录与计算的一致性。
    本报告结论仅适用于已列出的仿真工况，无法据此保证整个连续参数域或真实设备的性能。</p>
    {''.join(sections)}""" + ui.FILTERS, encoding="utf-8")
    print(dest / "report.html")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", type=Path, default=OUT)
    main(parser.parse_args().root.resolve())
