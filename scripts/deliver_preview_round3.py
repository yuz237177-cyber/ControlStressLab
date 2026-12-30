"""Create the runnable research profile only after the audited round passes."""

import argparse
import json
import subprocess
import sys
import time

from controlstresslab.experiment import atomic_json, sha
import study_preview_tenth_second as study


def wait_for_result(minutes, round_number):
    root = study.OUT / f'frozen-r{round_number}'
    receipt = root / 'validation-receipt.json'
    phase = 'duration-prior' if round_number == 4 else 'onset-guard'
    selection = study.OUT / phase / 'selection.json'
    deadline = time.monotonic() + minutes * 60
    while not receipt.exists():
        if selection.exists() and not study.read(selection)['eligible']:
            return None
        if time.monotonic() >= deadline:
            raise TimeoutError('Audited validation receipt did not appear')
        time.sleep(15)
    return study.read(receipt)


def run(name, *args):
    path = study.ROOT / 'scripts' / name
    subprocess.run([sys.executable, str(path), *map(str, args)], cwd=study.ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--wait-minutes', type=int, default=90)
    parser.add_argument('--round', type=int, choices=(3,4), default=3)
    args = parser.parse_args()
    receipt = wait_for_result(args.wait_minutes, args.round)
    if not receipt or not receipt['finite_study_passed']:
        print('Strict qualification has not passed', flush=True)
        return

    root = study.OUT / f'frozen-r{args.round}'
    validation = study.OUT / f'validation-r{args.round}'
    long = study.OUT / f'long-r{args.round}'
    frozen_file = root / 'selection.json'
    freeze = study.read(frozen_file)
    for stage, key in ((validation, 'validation_audit_sha256'), (long, 'recovery_audit_sha256')):
        audit_file = stage / 'independent-raw-audit.json'
        assert sha(audit_file) == receipt[key] and study.read(audit_file)['passed']
    seen_count = {3:424,4:596}[args.round]
    assert freeze['chosen']['cases'] == freeze['chosen']['passes'] == seen_count
    records = [r for r in study.read(validation / 'results.json') if r['method'] == 'preview']
    assert len(records) == 172 and all(r['passed'] for r in records)
    assert all(r['long_recovery_passed'] for r in study.read(long / 'results.json'))
    worst = max(records, key=lambda r: r['nrmse'])
    example = study.read((study.OUT / worst['trace_file']).with_name('config.json'))

    draft = root / 'profile.json'
    replay = root / 'integration-replay'
    config = study.ROOT / 'configs/research-preview-010.json'
    report = study.OUT / 'report'
    doc = study.ROOT / 'docs/PREVIEW_TENTH_SECOND_RESULTS.md'
    for path in (draft, replay, config, report, doc):
        if path.exists():
            raise FileExistsError(path)

    profile = dict(schema='qualified-preview-research-1.0', round=args.round,
        controller=dict(module=freeze['factory_module'], factory=freeze['factory_class'],
                        parameters=freeze['chosen']['parameters']),
        default_experiment=example,
        evidence=dict(frozen_selection_file=frozen_file.relative_to(study.ROOT).as_posix(),
                      frozen_selection_sha256=sha(frozen_file), validation_receipt_sha256=sha(root / 'validation-receipt.json')))
    atomic_json(draft, profile)
    run('run_preview_010.py', '--profile', draft, '--output', replay)
    replayed = study.read(replay / 'run.json')
    assert replayed['passed'] and replayed['input_sha256'] == worst['input_sha256']
    assert abs(replayed['nrmse'] - worst['nrmse']) <= 1e-10
    assert abs(replayed['input_variation_rate'] - worst['input_variation_rate']) <= 1e-9
    assert replayed['trace_sha256'] == worst['trace_sha256']

    run('report_preview_tenth_second.py')
    relative = '../' + study.OUT.relative_to(study.ROOT).as_posix()
    worst_error = receipt['validation']['preview_worst_nrmse'] * 100
    worst_variation = receipt['validation']['preview_worst_variation']
    offset_mm = 1000 * freeze['chosen']['parameters'].get('internal_reference_offset', 0.)
    prior_counts = '170/172和168/172' if args.round == 3 else '170/172、168/172和171/172'
    doc.write_text(f'''# 二阶抗扰 5% 仿真验收结果

冻结方案在完整开发集通过{seen_count}/{seen_count}，在第{args.round}批全新输入通过172/172，另通过12/12条120秒恢复测试。最新验收的最坏NRMSE为{worst_error:.6f}%，动作变化率最大{worst_variation:.6f}/s。最大测量延迟0.10秒，限幅5 N，按原外部参考和0.5–12秒窗口逐工况评分。

先前各批输入的通过数分别为{prior_counts}。这些失利记录都已保留，进入后续开发。最新一批输入在候选冻结后生成，与此前观察过的输入逐条核对哈希。原PID基线使用相同输入复现并保留。

选中方案使用{offset_mm:g} mm内部参考偏置，计算误差时仍使用外部参考。启动质量估计来自此前的测量和执行输入，脉冲估计仅使用已经到达的测量。结论适用于这些预声明的合成仿真工况，硬件性能和全连续域稳定性尚待研究。

[验收报告和图表]({relative}/report/report.html) · [冻结记录]({relative}/frozen-r{args.round}/selection.json) · [独立复核与结论]({relative}/frozen-r{args.round}/validation-receipt.json) · [可运行研究预设](../configs/research-preview-010.json) · [确定性回放]({relative}/frozen-r{args.round}/integration-replay/report.html)
''', encoding='utf-8')
    atomic_json(config, profile)
    run('verify_preview_tenth_delivery.py')
    target = study.ROOT / 'docs/FIVE_PERCENT_TARGET.json'
    goal = study.read(target)
    assert goal['status'] == 'development_pending_strict_validation'
    goal['status'] = 'passed_declared_finite_validation'
    goal['validation_receipt'] = (root / 'validation-receipt.json').relative_to(study.ROOT).as_posix()
    atomic_json(target, goal)
    print(json.dumps(dict(delivery_passed=True, profile=str(config), report=str(report / 'report.html'))), flush=True)


if __name__ == '__main__':
    main()
