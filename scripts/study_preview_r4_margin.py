"""Repeat frozen R4 boundary conditions on eight new noise sequences."""

from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path
import random

import study_preview_tenth_second as study
from controlstresslab.experiment import atomic_json, sha
from controlstresslab.tuning_protocol import digest, input_payload
from frozen_preview_evaluation import worker


HISTORICAL = study.OUT
OUT = study.ROOT / 'outputs/preview-r4-margin-noise-01'
PROTOCOL = study.ROOT / 'docs/PREVIEW_R4_MARGIN_PROTOCOL.md'
SEEDS = tuple(range(271101, 271109))


def cases_for_screen():
    negative = list(product((.5, 1.8), (-2.,), (1.2, 7.8), (.6, 2.4)))
    positive = list(product((.5, 1.8), (2.,), (7.8,), (2.4,)))
    no_load = list(product((.5, 1.8), (0.,), (1.2,), (.6,)))
    return [dict(family=family, config=study.case(mass, .1, force, start, width, seed))
            for seed in SEEDS
            for family, cells in (('negative', negative), ('positive', positive), ('no_load', no_load))
            for mass, force, start, width in cells]


def setup_worker():
    study.OUT = OUT


def main():
    freeze = HISTORICAL / 'frozen-r4/selection.json'
    receipt = HISTORICAL / 'frozen-r4/validation-receipt.json'
    source = study.read(freeze)
    assert study.read(receipt)['finite_study_passed']
    assert study.read(receipt)['validation']['frozen_selection_sha256'] == sha(freeze)
    study.assert_sources(source['source_sha256'])

    observed = set(study.read(HISTORICAL / 'frozen-r4/observed-input-index.json'))
    for stage in ('validation-r4', 'long-r4'):
        historical_plan = study.read(HISTORICAL / stage / 'plan.json')
        observed.update(historical_plan['input_sha256'])
        used_seeds = {case['config']['conditions']['seed'] for case in historical_plan['cases']}
        assert not set(SEEDS) & used_seeds
    cases = cases_for_screen()
    hashes = [digest(input_payload(case['config'])) for case in cases]
    assert len(hashes) == len(set(hashes)) == 96
    assert not set(hashes) & observed

    OUT.mkdir()
    (OUT / 'protocol.md').write_bytes(PROTOCOL.read_bytes())
    (OUT / 'frozen-selection.json').write_bytes(freeze.read_bytes())
    jobs = study.jobs_for(OUT, cases, [('preview', source['chosen']['candidate_id'], source['chosen']['parameters'])])
    random.Random(271001).shuffle(jobs)
    for job in jobs:
        job.update(factory_module=source['factory_module'], factory_class=source['factory_class'])
    atomic_json(OUT / 'plan.json', dict(created=study.now(), expected_runs=len(jobs), cases=cases,
        input_sha256=hashes, noise_seeds=SEEDS, order=[job['case_index'] for job in jobs],
        compared_prior_input_count=len(observed), frozen_selection_sha256=sha(freeze),
        original_validation_receipt_sha256=sha(receipt), runner_sha256=sha(Path(__file__)),
        protocol_sha256=sha(PROTOCOL)))

    results = []
    with ProcessPoolExecutor(max_workers=12, initializer=setup_worker) as pool:
        for result in pool.map(worker, jobs):
            results.append(result)
            if len(results) % 12 == 0 or len(results) == len(jobs):
                atomic_json(OUT / 'results.json', results)
                print(f'{len(results)}/{len(jobs)} completed, {sum(not r["passed"] for r in results)} outside limits', flush=True)
    assert {r['input_sha256'] for r in results} == set(hashes)
    study.assert_sources(source['source_sha256'])
    assert sha(freeze) == sha(OUT / 'frozen-selection.json')
    atomic_json(OUT / 'summary.json', dict(cases=len(results), passes=sum(r['passed'] for r in results),
        worst_nrmse=max((r['nrmse'] for r in results if r['nrmse'] is not None), default=None),
        worst_input_variation_rate=max((r['input_variation_rate'] for r in results if r['input_variation_rate'] is not None), default=None),
        failures=[r for r in results if not r['passed']], frozen_selection_sha256=sha(freeze)))


if __name__ == '__main__':
    main()
