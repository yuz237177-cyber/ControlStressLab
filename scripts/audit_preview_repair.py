"""Independently replay repair runs with Python 3.9 / SciPy. No product imports.

Run with one or more phase folders, e.g. outputs/preview-repair-01/diagnosis.
Parallelize whole causal comparison groups so no cross-shard pair is lost.
"""
import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

if __name__ == '__main__':
    # Also inherited by Windows child processes at spawn.
    for key in ('MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS'):
        os.environ[key] = '1'

import audit_preview_convex as convex
import audit_preview_tenth_second as replay


def duration_prior(ctl, row):
    if float(row['estimated_mass']) <= .8:
        return ctl.get('light_duration_log_odds', ctl['duration_log_odds'])
    return ctl['duration_log_odds']


def replay_posterior(k, ctl, p, raw, log, nominal, step):
    # Use the independently checked mass selection, not the logged prior.
    local = dict(ctl, duration_log_odds=duration_prior(ctl, log[k]))
    return convex.posterior_replay(k, local, p, raw, log, nominal, step)


def verify_record(root, record, case):
    folder = (root / record['trace_file']).parent
    cfg = case['config']
    assert replay.read(folder / 'config.json') == cfg
    assert replay.read(folder / 'result.json') == record
    p = replay.read(folder / 'input.json')
    cond = cfg['conditions']
    assert p['plant'] == cfg['plant'] and .5 <= p['plant']['mass_kg'] <= 1.8
    assert p['dt_s'] == cond['dt_s'] == .02 and cond['noise_std'] == .005
    assert p['duration_s'] == cond['duration_s'] in (12., 120.)
    delay = round(cond['measurement_delay_s'] / .02)
    assert 0 <= delay <= 5 and abs(delay * .02 - p['measurement_delay_s']) < 1e-12
    assert p['measurement_delay_s'] == cond['measurement_delay_s']
    n = round(p['duration_s'] / .02)
    assert p['reference'] == [0.] * 25 + [.5] * (n + 1 - 25)
    d = cfg['disturbance']
    start, width = round(d['start_s'] / .02), round(d['pulse_width_s'] / .02)
    assert 60 <= start <= 390 and 30 <= width <= 120 and abs(d['amplitude']) <= 2.
    assert p['disturbance'] == [d['amplitude'] if start <= k < start + width else 0.
                                for k in range(n + 1)]
    ctl = record['controller']
    assert record['method'] == 'preview' and ctl['first_move_epigraph']
    assert ctl['estimator'] == 'finite_pulse_amplitude_integrated_model_average'
    assert ctl['internal_reference_offset'] == .004 and ctl['input_limit'] == 5.
    # 'solver' in the original parameters describes the preparation QP.
    for name, value in record['parameters'].items():
        if name != 'solver':
            assert ctl[name] == value, (name, ctl[name], value)
    assert ctl['solver'] == 'clarabel_first_move_L1'
    repair = 'startup_move_weight' in ctl
    if repair:
        assert ctl['startup_move_end_s'] == 1.2 and ctl['light_mass_estimate_max_kg'] == .8
    startup = ctl.get('startup_move_weight', ctl['fixed_move_weight'])
    log = replay.rows(folder / 'observer.csv')
    assert len(log) == n
    for k, row in enumerate(log):
        assert int(row['sample_index']) == k
        weight = startup if k < 60 else ctl['fixed_move_weight']
        assert abs(float(row['effective_move_weight']) - weight) < 1e-14, (folder, k)
        if repair:
            assert float(row['duration_log_odds_used']) == duration_prior(ctl, row), (folder, k)
        assert (row['model_average_active'] == 'True') == (k - delay >= 60)
        if row['solver_success'] == 'True':
            assert row['first_move_solver_status'] == 'Solved'
            assert 0 <= float(row['first_move_KKT_residual']) <= 1e-7
    return n


def audit_chunk(folder, chunk):
    # Each process has its own copy of the old auditor. Only the posterior
    # coefficient changes. Legacy physics, metrics and solver checks run as-is.
    replay.OUT = folder.parent
    replay.posterior_replay = replay_posterior
    rows = [r for r, _ in chunk]
    steps = sum(verify_record(replay.OUT, r, case) for r, case in chunk)
    with TemporaryDirectory(dir=folder) as temp:
        shard = Path(temp)
        (shard / 'plan.json').write_text(json.dumps(dict(expected_runs=len(rows))), encoding='utf-8')
        (shard / 'results.json').write_text(json.dumps(rows), encoding='utf-8')
        replay.audit(shard)
        result = replay.read(shard / 'independent-raw-audit.json')
        for name in ('plan.json', 'results.json'):
            del result['files_sha256'][(shard / name).relative_to(replay.OUT).as_posix()]
    assert result['passed'] and result['records'] == len(rows)
    assert result['sampled_epigraph_QPs'] == 9 * len(rows)
    assert result['sampled_posterior_state_checks'] == 6 * len(rows)
    result['schedule_steps'] = steps
    return result


def partition(folder, workers):
    plan = replay.read(folder / 'plan.json')
    records = replay.read(folder / 'results.json')
    cases, hashes = plan['cases'], plan['input_sha256']
    params = {entry['candidate_id']: entry['parameters'] for entry in plan['candidates']}
    assert len(params) == len(plan['candidates'])
    assert len(cases) == len(hashes) == len(set(hashes))
    assert len(records) == plan['expected_runs'] == len(cases) * len(params) > 0
    seen = set()
    groups = defaultdict(list)
    for r in records:
        cid, index = r['candidate_id'], r['case_index']
        assert 0 <= index < len(cases) and (cid, index) not in seen
        seen.add((cid, index))
        assert r['parameters'] == params[cid] and r['input_sha256'] == hashes[index]
        assert folder in (folder.parent / r['trace_file']).resolve().parents
        case = cases[index]
        cfg = case['config']
        cond = cfg['conditions']
        key = cid, cfg['plant']['mass_kg'], round(cond['measurement_delay_s'] / .02), cond['seed']
        groups[key].append((r, case))
    assert len({r['trace_file'] for r in records}) == len(records)
    chunks = [[] for _ in range(min(workers, len(groups)))]
    for group in sorted(groups.values(), key=len, reverse=True):
        min(chunks, key=len).extend(group)
    return chunks


def audit(folder, workers=6):
    if not __debug__:
        raise RuntimeError('This audit requires assertion checks. Run Python without -O.')
    folder = Path(folder).resolve()
    target = folder / 'independent-raw-audit.json'
    sources = {p.name: replay.sha(p) for p in map(Path, (__file__, replay.__file__, convex.__file__))}
    if target.exists():
        prior = replay.read(target)
        assert prior['passed'] and prior['audit_sha256'] == sources
        for name, expected in prior.pop('files_sha256').items():
            assert replay.sha(folder.parent / name) == expected, name
        return prior
    manifest = {(folder / name).relative_to(folder.parent).as_posix(): replay.sha(folder / name)
                for name in ('plan.json', 'results.json')}
    chunks = partition(folder, workers)
    combined = {}
    with ProcessPoolExecutor(max_workers=len(chunks)) as pool:
        futures = [pool.submit(audit_chunk, folder, chunk) for chunk in chunks]
        for future in futures:
            partial = future.result()
            hashes = partial.pop('files_sha256')
            assert not (manifest.keys() & hashes.keys())
            manifest.update(hashes)
            for name, value in partial.items():
                if name in ('scope', 'passed'):
                    combined[name] = value
                elif name.startswith('max_'):
                    combined[name] = max(combined.get(name, 0.), value)
                else:
                    combined[name] = combined.get(name, 0) + value
    assert combined['records'] == sum(map(len, chunks))
    for name in ('plan.json', 'results.json'):
        assert replay.sha(folder / name) == manifest[(folder / name).relative_to(folder.parent).as_posix()]
    combined.update(audit_sha256=sources, python=sys.version.split()[0])
    combined['scope'] += '. Includes complete candidate/input pairing and per-step cost/prior schedules.'
    with target.open('x', encoding='utf-8') as f:
        json.dump(dict(combined, files_sha256=manifest), f, indent=2, allow_nan=False)
    return combined


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folders', nargs='+', type=Path)
    parser.add_argument('--workers', type=int, default=6)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error('--workers must be positive')
    for phase in args.folders:
        print(phase, json.dumps(audit(phase, args.workers)), flush=True)
