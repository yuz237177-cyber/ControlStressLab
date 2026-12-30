"""Independent C20 vs raised-cosine reserve replay, including delayed decisions.

Run with the independent Python interpreter and one or more phase directories.
Uses no controller or product imports. Keep the legacy nine epigraph samples.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import math
import os
from pathlib import Path
import sys
from unittest.mock import patch

if __name__ == '__main__':
    for key in ('MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS'):
        os.environ[key] = '1'

import numpy as np
from scipy.linalg import cholesky, solve_triangular
from scipy.optimize import lsq_linear

import audit_preview_persistence as persistence
import audit_preview_repair as repair
from audit_preview_tenth_second import forecast, read, rows, sha


EXTRA_SAMPLES = (390, 406, 420)
BASE_PARAMETERS = dict(initial_observation_s=1.2, first_move_l1=.0002,
                       internal_reference_offset=.004, fixed_move_weight=.0003,
                       no_pulse_prior=.1, history_window_s=2.4, solver='bvls',
                       solver_iterations=200, duration_log_odds=8., light_duration_log_odds=4.,
                       persistence_samples=45, persistence_force=1., persistent_duration_log_odds=8.)


def reserve(ctl, j):
    """Analytic pulse profile in sample coordinates. Centre 406, radius 32."""
    delay = ctl['sampling']['measurement_delay_s']
    scale = ctl['reserve_peak_m'] * (delay / .1)**2
    return scale * math.cos(math.pi * (j - 406) / 64.)**2 if 374 < j < 438 else 0.


def check_schedule(log, ctl, config):
    assert ctl['latest_onset_s'] == 7.8 and ctl['reserve_half_span_s'] == .32
    assert ctl['reserve_confirmation_samples'] == 10 and ctl['reserve_confirmation_force'] == .75
    assert ctl['reserve_decision_sample'] == 294
    assert ctl['reserve_delay_scale_s'] == .1 and ctl['reserve_delay_power'] == 2
    assert ctl['effective_target_includes_reserve'] is True
    assert 0. < ctl['reserve_peak_m'] <= .03
    assert ctl['sampling']['measurement_delay_s'] == config['conditions']['measurement_delay_s']
    active = confirmed = False
    run = 0
    extras = []
    for k, row in enumerate(log):
        if k == 294:
            active = not confirmed
        assert row['reserve_confirmed_before'] == str(confirmed), k
        assert row['reserve_active'] == str(active), k
        extra = reserve(ctl, k) if active else 0.
        assert abs(float(row['reserve_extra_m']) - extra) < 1e-12, k
        # The unchanged internal_target and external reference are also checked
        # against the raw input by the original physical replay.
        expected = .504 if k >= 25 else 0.
        assert abs(float(row['effective_target']) - (expected + extra)) < 1e-12, k
        extras.append(extra)
        run = run + 1 if abs(float(row['estimated_disturbance'])) >= .75 else 0
        confirmed = confirmed or run >= 10
    return active, max(extras)


def future_extra(row, ctl):
    if row.get('reserve_active') != 'True':
        return np.zeros(80)
    k = int(row['sample_index'])
    return np.array([reserve(ctl, j) for j in range(k + 1, k + 81)])


def epigraph(row, ctl, h, linear, last_u, request):
    """Only the reference-dependent terms of the original QP change."""
    if row.get('reserve_active') == 'True':
        _, g = forecast(float(row['estimated_mass']))
        extra = future_extra(row, ctl)
        # All nonzero samples are after the original tracking mask turns on.
        linear = linear - g.T @ extra - 4. * ctl['input_weight'] * extra
    return repair.convex.first_move_epigraph(row, ctl, h, linear, last_u, request)


def first_move_gap(log, k, ctl):
    """Upper-bound the cost loss of fixing u[0] to its recorded value.

    Solve for a feasible tail, then minorize just the differentiable part of
    the objective by its tangent. Minimize this affine function PLUS the exact
    absolute-value term over the box. The first coordinate's minimum occurs at
    a box endpoint or the kink, so both signs and every subgradient at zero
    are covered. A less accurate feasible tail makes the bound looser.
    """
    row = log[k]
    f, g = forecast(float(row['estimated_mass']))
    x = np.array([float(row[t]) for t in ('estimated_output', 'estimated_velocity', 'estimated_disturbance')])
    prev = float(log[k-1]['requested_input'])
    first = float(row['requested_input'])
    weight = float(row['effective_move_weight'])
    penalty = float(row['first_move_l1_used'])
    limit = ctl['input_limit']
    assert abs(prev) <= limit and abs(first) <= limit
    # These three nonterminal horizons all have external reference 0.5 m.
    target = .504 + future_extra(row, ctl)
    diff = np.eye(80) - np.eye(80, k=-1)
    h = g.T @ g + weight * (diff.T @ diff) + ctl['input_weight'] * np.eye(80)
    d = g.T @ (f @ x - target) - ctl['input_weight'] * (4.*target - x[2])
    d[0] -= weight * prev
    factor = cholesky(h[1:, 1:], lower=True)
    rhs = solve_triangular(factor, -(d[1:] + h[1:, 0]*first), lower=True)
    fit = lsq_linear(factor.T, rhs, bounds=(-limit, limit), method='bvls', tol=1e-12, max_iter=200)
    assert fit.success and np.isfinite(fit.x).all()
    u = np.r_[first, np.clip(fit.x, -limit, limit)]
    gradient = 2.*(h @ u + d)
    gap0 = max(gradient[0]*(first - z) + penalty*(abs(first-prev) - abs(z-prev))
               for z in (-limit, prev, limit, first))
    gap = float(gap0 + np.sum(np.maximum(gradient[1:]*(u[1:]+limit), gradient[1:]*(u[1:]-limit))))
    assert math.isfinite(gap) and gap >= 0.
    return gap


def audit_chunk(folder, chunk):
    switched = switched_steps = steps = reserve_steps = enabled = effective = 0
    peaks, gaps = [], []
    for r, case in chunk:
        ctl = r['controller']
        assert ctl['dt'] == .02 and ctl['horizon'] == 80 and ctl['input_weight'] == 1e-6
        assert ctl['action_cost'] == 'startup_L2_then_fixed_plus_first_move_L1'
        assert ctl['move_weight'] == ctl['startup_move_weight'] == .0003
        assert ctl['move_deadband_fade_start_s'] == 12.7 and ctl['move_deadband_fade_seconds'] == 1.
        assert ctl['settled_first_move_l1'] == 1e-8 and ctl['input_limit'] == 5.
        assert ctl['likelihood_schedule'] == 'position_with_initial_onset_interval'
        assert ctl['sampling']['measurement_delay_s'] == case['config']['conditions']['measurement_delay_s']
        path = folder.parent/r['trace_file']
        log = rows(path.with_name('observer.csv'))
        raw = rows(path)
        assert len(raw) == len(log)+1
        for v, obs in zip(raw, log):
            assert float(v['requested_input']) == float(obs['requested_input']) == float(v['applied_input'])
            assert float(obs['effective_active_weight']) == float(obs['effective_quiet_weight']) == .0003
        count = persistence.check_persistence(log, ctl)
        switched += int(count > 0)
        switched_steps += count
        steps += len(log)
        if r['candidate_id'] == 20:
            assert r['parameters'] == BASE_PARAMETERS
            assert ctl['type'] == 'PreviewPersistenceMPC' and 'reserve_peak_m' not in ctl
            assert not {'reserve_active', 'reserve_extra_m', 'reserve_confirmed_before', 'effective_target'} & log[0].keys()
        else:
            assert r['candidate_id'] >= 21 and ctl['type'] == 'PreviewOnsetReserveMPC'
            assert r['parameters'] == dict(BASE_PARAMETERS, reserve_peak_m=ctl['reserve_peak_m'])
            active, peak = check_schedule(log, ctl, case['config'])
            enabled += int(active)
            effective += int(peak > 0.)
            peaks.append(peak)
            reserve_steps += len(log)
        gaps.extend(first_move_gap(log, k, ctl) for k in EXTRA_SAMPLES)
    # The original partitioning, physics, metrics, schedule, delayed causal
    # checks and six posterior / nine QP samples run unchanged in this worker.
    with patch.object(repair, 'duration_prior', persistence.duration_prior), \
            patch.object(repair.replay, 'first_move_epigraph', epigraph):
        result = repair.audit_chunk(folder, chunk)
    result.update(persistence_steps_checked=steps, light_switched_records=switched,
                  light_switched_steps=switched_steps, reserve_steps_checked=reserve_steps,
                  reserve_enabled_records=enabled, nonzero_reserve_records=effective,
                  max_reserve_extra_m=max(peaks, default=0.), extra_first_move_checks=len(gaps),
                  max_first_move_cost_gap_bound=max(gaps),
                  extra_gap_above_1e_minus_7=sum(v > 1e-7 for v in gaps))
    return result


def audit(folder, workers=6):
    if not __debug__:
        raise RuntimeError('Run with assertion checking enabled.')
    folder = Path(folder).resolve()
    target = folder/'independent-raw-audit.json'
    modules = (persistence, repair, repair.replay, repair.convex)
    sources = {p.name: sha(p) for p in map(Path, [__file__] + [m.__file__ for m in modules])}
    if target.exists():
        prior = read(target)
        assert prior['passed'] and prior['audit_sha256'] == sources
        for name, expected in prior.pop('files_sha256').items():
            assert sha(folder.parent/name) == expected, name
        return prior
    inputs = {(folder/name).relative_to(folder.parent).as_posix(): sha(folder/name)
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
    assert combined['schedule_steps'] == combined['persistence_steps_checked']
    assert combined['extra_first_move_checks'] == len(EXTRA_SAMPLES)*combined['records']
    for name, expected in inputs.items():
        assert sha(folder.parent/name) == expected
    combined.update(audit_sha256=sources, python=sys.version.split()[0], gap_samples=EXTRA_SAMPLES)
    combined['scope'] += ('. Includes complete pairing and per-step costs, persistence, reserve eligibility, '
                          'extra target and decision history. The three additional upper bounds on '
                          'first-move objective gaps and the count exceeding 1e-7 are diagnostics, '
                          'separate from the nine KKT checks.')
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
