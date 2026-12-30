"""Plot two paired development cases from the saved results."""

import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'outputs/preview-tenth-second-2026-11-03'


def read_run(phase, candidate, case):
    folder = BASE / phase / 'screening' / f'preview-c{candidate}-{case:03d}'
    with (folder / 'trace.csv').open(encoding='utf-8') as file:
        trace = list(csv.DictReader(file))
    with (folder / 'observer.csv').open(encoding='utf-8') as file:
        observer = list(csv.DictReader(file))
    record = json.loads((folder / 'result.json').read_text(encoding='utf-8'))
    return trace, observer, record


def values(rows, name):
    return np.array([float(row[name]) for row in rows], dtype=float)


def main():
    output = BASE / 'noise-tradeoff-2026-11-15'
    if output.exists():
        raise FileExistsError(output)
    output.mkdir()
    plt.rcParams.update({'font.family': ['Microsoft YaHei', 'DejaVu Sans'], 'axes.unicode_minus': False})
    for case, onset, stop, title, name in (
            (388, 1.2, 1.8, '早期负向脉冲：更快的响应减小了位置跌落', 'early-pulse'),
            (391, 7.8, 10.2, '晚期负向脉冲：连续测量降低了扰动前的动作变化', 'quiet-actions')):
        fig, axes = plt.subplots(3, 1, figsize=(10, 8), sharex=True, layout='constrained')
        inputs = []
        for phase, candidate, label, color in (
                ('fixed-first-move', 2, '首步动作代价', '#225f9d'),
                ('evidence-tempered', 0, '连续位置证据', '#b54a32')):
            trace, observer, record = read_run(phase, candidate, case)
            inputs.append(record['input_sha256'])
            time = values(trace[:-1], 'time_s')
            command = values(trace[:-1], 'applied_input')
            display = f"{label}（误差 {100*record['nrmse']:.3f}%，动作 {record['input_variation_rate']:.3f}/s）"
            axes[0].plot(time, values(trace[:-1], 'output'), label=display, color=color, lw=1.9)
            axes[1].plot(time, command, color=color, lw=1.3)
            if case == 388:
                axes[2].plot(time, values(observer, 'estimated_disturbance'), color=color, lw=1.6)
            else:
                change = np.r_[0., np.abs(np.diff(command))]
                change[time <= .5 + 1e-12] = 0.
                axes[2].plot(time, np.cumsum(change), color=color, lw=1.6)
        assert inputs[0] == inputs[1]
        axes[0].axhline(.5, color='#4a4a4a', ls='--', lw=1)
        axes[0].set_ylabel('位置 (m)')
        axes[0].legend(loc='best', fontsize=9)
        axes[0].set_title(title)
        axes[1].axhline(5, color='#4a4a4a', ls='--', lw=1)
        axes[1].set_ylabel('实际输入 (N)')
        axes[2].set_xlabel('时间 (s)')
        if case == 388:
            axes[2].step(time, values(trace[:-1], 'disturbance'), color='#4a4a4a', ls='--',
                         where='post', label='实际扰动')
            axes[2].set_ylabel('扰动力估计 (N)')
            axes[2].legend(loc='best', fontsize=9)
            axes[2].set_xlim(.95, 2.6)
        else:
            axes[2].axhline(115, color='#4a4a4a', ls='--', label='整窗动作上限 115 N')
            axes[2].set_ylabel('累计动作变化量 (N)')
            axes[2].legend(loc='best', fontsize=9)
            axes[2].set_xlim(.5, 12)
        for axis in axes:
            axis.axvspan(onset, stop, color='#979797', alpha=.14)
            axis.grid(alpha=.18)
        for suffix in ('png', 'svg'):
            fig.savefig(output / f'{name}.{suffix}', dpi=170)
        plt.close(fig)
    print(output)


if __name__ == '__main__':
    main()
