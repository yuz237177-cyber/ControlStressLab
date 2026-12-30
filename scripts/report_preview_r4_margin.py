"""Render the audited R4 noise-margin checks and retain links to every trace."""

import csv
from html import escape
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt
import numpy as np

from controlstresslab.experiment import atomic_json, sha


OUT = Path(__file__).resolve().parents[1] / 'outputs/preview-r4-margin-noise-01'


def read(name):
    return json.loads((OUT / name).read_text(encoding='utf-8'))


def cell_for(case):
    config = case['config']
    shape = config['disturbance']
    return (config['plant']['mass_kg'], shape['amplitude'], shape['start_s'], shape['pulse_width_s'])


def label(cell):
    mass, force, onset, duration = cell
    if force == 0:
        return f'{mass:g} kg  无扰动'
    return f'{mass:g} kg  {force:+g} N  {onset:g} s / {duration:g} s'


def column(rows, name):
    return np.array([float(row[name]) if row[name] else np.nan for row in rows])


def write_figure(figure, name):
    for extension in ('png', 'svg'):
        figure.savefig(OUT / f'{name}.{extension}', dpi=160)
    plt.close(figure)


def rank_plot(groups):
    figure, ax = plt.subplots(figsize=(11, 7), layout='constrained')
    for index, (cell, rows) in enumerate(groups.items()):
        for offset, row in zip(np.linspace(-.2, .2, len(rows)), rows):
            ax.scatter(100 * row['nrmse'], index + offset, s=45,
                       color='#267458' if row['passed'] else '#a62f2d', zorder=3)
    ax.axvline(5., color='#ba5345', ls='--', lw=1.5, label='5% 门槛')
    ax.set_yticks(list(range(len(groups))), [label(cell) for cell in groups])
    ax.invert_yaxis()
    ax.grid(axis='x', alpha=.25)
    ax.set_xlabel('0.5–12 秒 NRMSE (%)')
    ax.set_title('第四轮冻结方案对 8 条新噪声序列的复测')
    ax.legend(loc='lower right')
    write_figure(figure, 'noise-margin')


def worst_plot(result, case):
    trace = OUT / result['trace_file']
    with trace.open(encoding='utf-8', newline='') as stream:
        rows = list(csv.DictReader(stream))
    with trace.with_name('observer.csv').open(encoding='utf-8', newline='') as stream:
        observer = list(csv.DictReader(stream))
    t = column(rows, 'time_s')
    intervals = column(rows, 'interval_s')
    reference = column(rows, 'reference')
    output = column(rows, 'output')
    cell = cell_for(case)
    start, stop = cell[2], cell[2] + cell[3]
    seed = case['config']['conditions']['seed']
    energy = (reference - output) ** 2 * intervals
    window = t >= .5 - 1e-12
    cuts = (window & (t < start - 1e-12), window & (t >= start - 1e-12) & (t < stop - 1e-12),
            window & (t >= stop - 1e-12))
    energy_fractions = [float(energy[segment].sum() / energy[window].sum()) for segment in cuts]
    figure, axes = plt.subplots(3, sharex=True, figsize=(11, 8), layout='constrained')
    axes[0].plot(t, reference, '--', color='#666666', label='外部参考')
    axes[0].plot(t, output, color='#136e71', lw=2, label='对象输出')
    axes[0].set_ylabel('位置 (m)')
    axes[0].legend(loc='lower right')
    axes[1].step(t, column(rows, 'disturbance'), where='post', color='#666666', label='真实扰动')
    axes[1].plot(.02 * column(observer, 'sample_index'), column(observer, 'estimated_disturbance'),
                 color='#ad5246', lw=1.6, label='估计扰动')
    axes[1].set_ylabel('扰动力 (N)')
    axes[1].legend(loc='best')
    axes[2].plot(t, column(rows, 'applied_input'), color='#325889', lw=1.6)
    axes[2].axhline(5, color='#666666', ls='--', lw=.9)
    axes[2].axhline(-5, color='#666666', ls='--', lw=.9)
    axes[2].set_xlabel('时间 (s)')
    axes[2].set_ylabel('实际控制力 (N)')
    for ax in axes:
        ax.axvspan(0, .5, alpha=.14, color='#6b7482')
        if cell[1]:
            ax.axvspan(start, stop, alpha=.10, color='#b59554')
        ax.grid(alpha=.19)
    figure.suptitle(f'最坏工况  {label(cell)}  种子 {seed}  NRMSE {100 * result["nrmse"]:.4f}%')
    write_figure(figure, 'worst-trajectory')
    return energy_fractions if cell[1] else None


def main():
    plan, summary, audit, results = (read(name) for name in ('plan.json', 'summary.json', 'independent-raw-audit.json', 'results.json'))
    assert audit['passed'] and audit['records'] == len(results) == plan['expected_runs']
    assert audit['files_sha256']['results.json'] == sha(OUT / 'results.json')
    plt.rcParams.update({'font.family': ['Microsoft YaHei', 'DejaVu Sans'], 'axes.unicode_minus': False})
    groups = {}
    for row in sorted(results, key=lambda row: row['case_index']):
        case = plan['cases'][row['case_index']]
        groups.setdefault(cell_for(case), []).append(row)
    assert len(groups) == 12 and all(len(rows) == 8 for rows in groups.values())
    rank_plot(groups)
    worst = max(results, key=lambda row: row['nrmse'])
    worst_case = plan['cases'][worst['case_index']]
    fractions = worst_plot(worst, worst_case)
    case_summary = [dict(physical_case=cell, passes=sum(row['passed'] for row in rows),
                         worst_nrmse=max(row['nrmse'] for row in rows)) for cell, rows in groups.items()]
    atomic_json(OUT / 'analysis.json', dict(groups=case_summary, worst_case=worst_case,
        worst_result=worst, worst_squared_error_fractions_before_during_after_pulse=fractions,
        prior_172_case_validation_retained=True, input_manifest_sha256=sha(OUT / 'plan.json'),
        independent_audit_sha256=sha(OUT / 'independent-raw-audit.json')))
    cells = ''.join(f'<tr><td>{escape(label(row["physical_case"]))}</td><td>{row["passes"]}/8</td>'
                    f'<td>{100*row["worst_nrmse"]:.6f}%</td></tr>' for row in case_summary)
    details = []
    for row in sorted(results, key=lambda row: row['nrmse'], reverse=True):
        case = plan['cases'][row['case_index']]
        details.append(f'<tr><td>{escape(label(cell_for(case)))}</td><td>{case["config"]["conditions"]["seed"]}</td>'
            f'<td>{100*row["nrmse"]:.6f}%</td><td>{row["input_variation_rate"]:.4f}/s</td>'
            f'<td>{"通过" if row["passed"] else "超标"}</td><td><a href="{escape(row["trace_file"], quote=True)}">轨迹 CSV</a></td></tr>')
    breakdown = '' if fractions is None else '<p>最坏轨迹的平方误差按扰动前、扰动期间、扰动后分解，各段占比分别为 ' + '、'.join(f'{value:.1%}' for value in fractions) + '。</p>'
    (OUT / 'report.html').write_text(f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<title>二阶抗扰噪声余量复核</title><style>body{{max-width:1080px;margin:2rem auto;padding:0 1.2rem;font:16px/1.65 'Microsoft YaHei',sans-serif;color:#1e282c}}img{{width:100%;height:auto}}table{{border-collapse:collapse;width:100%;margin:1em 0}}th,td{{padding:.45em;border-bottom:1px solid #d7dcdf;text-align:left}}a{{color:#12676a}}</style>
<h1>二阶抗扰噪声余量复核</h1><p>冻结控制器共通过 <strong>{summary['passes']}/{summary['cases']}</strong> 条轨迹，最坏 NRMSE <strong>{100*summary['worst_nrmse']:.6f}%</strong>，最大动作变化率 {summary['worst_input_variation_rate']:.4f}/s。</p>
<p>12 种物理工况各复用 8 条新噪声序列。固定延迟 0.10 秒，限幅 5 N，评分窗口 0.5–12 秒。结果是这批边界测试的实际表现。<a href="protocol.md">实验设计</a> · <a href="analysis.json">分组结果</a> · <a href="independent-raw-audit.json">独立复算</a></p>
<h2>各工况误差分布</h2><a href="noise-margin.svg"><img src="noise-margin.png" alt="逐工况误差分布"></a>
<table><thead><tr><th>质量、扰动、起点 / 时长</th><th>通过数</th><th>最坏 NRMSE</th></tr></thead><tbody>{cells}</tbody></table>
<h2>最坏工况</h2>{breakdown}<a href="worst-trajectory.svg"><img src="worst-trajectory.png" alt="最坏轨迹与力的估计"></a>
<h2>全部结果</h2><table><thead><tr><th>物理工况</th><th>种子</th><th>NRMSE</th><th>动作变化率</th><th>结果</th><th>原始数据</th></tr></thead><tbody>{''.join(details)}</tbody></table></html>''', encoding='utf-8')
    print(OUT / 'report.html')


if __name__ == '__main__':
    main()
