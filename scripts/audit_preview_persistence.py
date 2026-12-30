"""Check the fourth repair group's causal persistence gate and R4 comparison.

Pass one or more phase folders. Uses the independent Python 3.9 environment.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import math
import os
from pathlib import Path
import sys

if __name__ == '__main__':
    for key in ('MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS'):
        os.environ[key] = '1'

import audit_preview_repair as repair
from audit_preview_tenth_second import read, rows, sha


base_prior = repair.duration_prior


def duration_prior(ctl, row):
    """Reconstruct the prior using the separately verified pre-update counter."""
    if ('persistence_samples' in ctl and float(row['estimated_mass']) <= .8
            and int(row['strong_run_before']) == ctl['persistence_samples']):
        return ctl['persistent_duration_log_odds']
    return base_prior(ctl, row)


def check_persistence(log, ctl):
    """Only earlier force estimates can change the prior used at the current step."""
    samples = ctl['persistence_samples']
    threshold = ctl['persistence_force']
    assert samples == 45 and threshold == 1.
    assert ctl['light_duration_log_odds'] == 4.
    assert ctl['duration_log_odds'] == ctl['persistent_duration_log_odds'] == 8.
    run = switched_steps = 0
    for k, row in enumerate(log):
        assert int(row['strong_run_before']) == run, (k, row['strong_run_before'], run)
        light = float(row['estimated_mass']) <= .8
        expected = 4. if light and run < samples else 8.
        assert float(row['duration_log_odds_used']) == expected, (k, expected)
        switched_steps += int(light and run == samples)
        force = float(row['estimated_disturbance'])
        assert math.isfinite(force)
        if run < samples:
            run = run + 1 if abs(force) >= threshold else 0
    return switched_steps


def audit_chunk(folder, chunk):
    checked = switched = switched_steps = 0
    for record, _ in chunk:
        ctl = record['controller']
        if record['candidate_id'] == 0:
            assert ctl['type'] == 'PreviewDurationPriorMPC' and 'persistence_samples' not in ctl
            continue
        assert ctl['type'] == 'PreviewPersistenceMPC'
        assert 'startup_move_weight' in ctl
        log = rows((folder.parent / record['trace_file']).with_name('observer.csv'))
        count = check_persistence(log, ctl)
        checked += len(log)
        switched += int(count > 0)
        switched_steps += count

    # This worker alone adapts the existing every-step and sampled replay checks.
    repair.duration_prior = duration_prior
    try:
        result = repair.audit_chunk(folder, chunk)
    finally:
        repair.duration_prior = base_prior
    result.update(persistence_steps_checked=checked, light_switched_records=switched,
                  light_switched_steps=switched_steps)
    return result


def audit(folder, workers=6):
    if not __debug__:
        raise RuntimeError('Run the independent auditor without -O.')
    folder = Path(folder).resolve()
    target = folder / 'independent-raw-audit.json'
    sources = {p.name: sha(p) for p in map(Path, (
        __file__, repair.__file__, repair.replay.__file__, repair.convex.__file__))}
    if target.exists():
        prior = read(target)
        assert prior['passed'] and prior['audit_sha256'] == sources
        for name, expected in prior.pop('files_sha256').items():
            assert sha(folder.parent / name) == expected, name
        return prior

    inputs = {(folder / name).relative_to(folder.parent).as_posix(): sha(folder / name)
              for name in ('plan.json', 'results.json')}
    manifest = inputs.copy()
    chunks = repair.partition(folder, workers)
    combined = {}
    with ProcessPoolExecutor(max_workers=len(chunks)) as pool:
        futures = [pool.submit(audit_chunk, folder, chunk) for chunk in chunks]
        for future in futures:
            part = future.result()
            hashes = part.pop('files_sha256')
            assert not (manifest.keys() & hashes.keys())
            manifest.update(hashes)
            for key, value in part.items():
                if key in ('scope', 'passed'):
                    combined[key] = value
                elif key.startswith('max_'):
                    combined[key] = max(combined.get(key, 0.), value)
                else:
                    combined[key] = combined.get(key, 0) + value
    assert combined['records'] == sum(map(len, chunks))
    assert combined['persistence_steps_checked'] > 0
    for name, expected in inputs.items():
        assert sha(folder.parent / name) == expected
    combined.update(audit_sha256=sources, python=sys.version.split()[0])
    combined['scope'] += ('. Includes candidate/input pairing and per-step cost, prior and '
                          'latched run length from previous logged force estimates.')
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
