"""Advance a completed, independently audited candidate into fresh round four."""

import argparse
import itertools
import json
from pathlib import Path
import random
import time

from advance_preview_round3 import audit
from controlstresslab.experiment import atomic_json, sha
from controlstresslab.tuning_protocol import digest, input_payload
from freeze_preview_round3 import evaluate
import study_preview_tenth_second as study
from study_preview_weighted import jobs_for


def fresh_cases():
    cases = []
    for index, seed in enumerate(range(263101, 263105)):
        cases.extend(study.space_filling(32, seed, 264001 + 32 * index))
    cases += study.corners(263991)
    cases.extend(dict(family='no_load', config=study.case(mass, delay, 0., 1.2, .6, 264201 + index))
        for index, (mass, delay) in enumerate(itertools.product((.5, 1.15, 1.8), (0., .02, .06, .1))))
    return cases


def recovery_cases():
    cases = [dict(family='long_pulse', config=study.case(m, d, a, 7.8, 2.4, 265001 + i, 120.))
        for i, (m, d, a) in enumerate(itertools.product((.5, 1.8), (0., .1), (-2., 2.)))]
    cases.extend(dict(family='long_no_load', config=study.case(m, d, 0., 1.2, .6, 265101 + i, 120.))
        for i, (m, d) in enumerate(itertools.product((.5, 1.8), (0., .1))))
    return cases


def select(python, minutes):
    phase = study.OUT / 'duration-prior'
    path = phase / 'selection.json'
    deadline = time.monotonic() + minutes * 60
    while not path.exists():
        if time.monotonic() > deadline:
            raise TimeoutError('Duration-prior development did not complete')
        time.sleep(15)
    result = study.read(path)
    if not result['eligible']:
        return None
    for stage in ('screening', 'full'):
        audit(f'duration-prior/{stage}', python)
    return min(result['candidates'], key=lambda r: (r['worst_nrmse'], r['worst_variation'], r['candidate_id']))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--audit-python', required=True)
    parser.add_argument('--wait-minutes', type=int, default=80)
    args = parser.parse_args()
    chosen = select(args.audit_python, args.wait_minutes)
    if not chosen:
        print('No eligible round-four candidate', flush=True)
        return
    assert chosen['passes'] == chosen['cases'] == 596
    phase = study.OUT / 'duration-prior'
    full = phase / 'full'
    version = study.read(full / 'plan.json')['source_sha256']
    for name in ('docs/PREVIEW_TENTH_FRESH_R4_PROTOCOL.md', Path(__file__).relative_to(study.ROOT).as_posix()):
        version[name] = sha(study.ROOT / name)
    study.assert_sources(version)
    freeze = study.OUT / 'frozen-r4'
    freeze.mkdir()
    module, controller = 'preview_duration_prior_mpc', 'PreviewDurationPriorMPC'
    selection_file = freeze / 'selection.json'
    atomic_json(selection_file, dict(round=4, phase='duration-prior', created=study.now(),
        chosen=chosen, source_sha256=version, factory_module=module, factory_class=controller,
        development_cases=596, unseen_design_not_generated_yet=True,
        development_results_sha256=sha(full / 'results.json'),
        development_audit_sha256=sha(full / 'independent-raw-audit.json'),
        authorized_target_sha256=sha(study.ROOT / 'docs/FIVE_PERCENT_TARGET.json')))
    receipt_hash = sha(selection_file)
    for name in version:
        target = freeze / 'source' / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((study.ROOT / name).read_bytes())
    print('FROZEN R4', json.dumps(chosen), flush=True)
    observed = study.previous_inputs()
    for path in sorted(study.OUT.rglob('input.json')):
        observed.setdefault(digest(study.read(path)), path.relative_to(study.ROOT).as_posix())
    atomic_json(freeze / 'observed-input-index.json', observed)
    comparisons = []
    for phase_name, cases, paired in (('validation-r4', fresh_cases(), True), ('long-r4', recovery_cases(), False)):
        hashes = [digest(input_payload(case['config'])) for case in cases]
        assert len(hashes) == len(set(hashes)) == (172 if paired else 12)
        assert not set(hashes) & observed.keys()
        observed.update(dict.fromkeys(hashes, 'this-frozen-round'))
        folder = study.OUT / phase_name
        folder.mkdir()
        jobs = jobs_for(folder, cases, [(chosen['candidate_id'], chosen)])
        if paired:
            jobs += study.jobs_for(folder, cases, [('baseline', -1, {})])
        random.Random(263021).shuffle(jobs)
        atomic_json(folder / 'plan.json', dict(created=study.now(), round=4, cases=cases, expected_runs=len(jobs),
            input_sha256=hashes, freeze_sha256=receipt_hash, all_inputs_distinct_from_observed=True))
        rows = evaluate(folder, jobs, module, controller)
        study.assert_sources(version)
        if paired:
            preview = [r for r in rows if r['method'] == 'preview']
            summary = dict(round=4, runs=len(rows), preview_cases=len(preview), preview_passes=sum(r['passed'] for r in preview),
                preview_worst_nrmse=max(r['nrmse'] for r in preview), preview_worst_variation=max(r['input_variation_rate'] for r in preview),
                baseline_passes=sum(r['passed'] for r in rows if r['method'] == 'baseline'), frozen_selection_sha256=receipt_hash)
        else:
            summary = dict(round=4, runs=len(rows), recovery_passes=sum(r['long_recovery_passed'] for r in rows),
                worst_tail_error=max(r['tail_max_error'] for r in rows), frozen_selection_sha256=receipt_hash)
        atomic_json(folder / 'summary.json', summary)
        print(phase_name, json.dumps(summary), flush=True)
        audit(phase_name, args.audit_python)
        comparisons.append((summary, sha(folder / 'independent-raw-audit.json')))
    (fresh, fresh_hash), (long, long_hash) = comparisons
    receipt = dict(finite_study_passed=fresh['preview_passes'] == 172 and long['recovery_passes'] == 12,
                   validation=fresh, long_recovery=long, validation_audit_sha256=fresh_hash, recovery_audit_sha256=long_hash)
    atomic_json(freeze / 'validation-receipt.json', receipt)
    print(json.dumps(receipt), flush=True)


if __name__ == '__main__':
    main()
