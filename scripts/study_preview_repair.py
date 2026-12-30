"""Paired R4 regression study. Writes only to a new output directory per phase."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import math
from pathlib import Path
import platform
import random

import clarabel
import numpy
import scipy

import study_preview_tenth_second as study
from controlstresslab.experiment import atomic_json, sha
from controlstresslab.tuning_protocol import input_payload, digest
from frozen_preview_evaluation import worker

ROOT = study.ROOT
BASE = study.OUT
MARGIN = ROOT / 'outputs/preview-r4-margin-noise-01'
OUT = ROOT / 'outputs/preview-repair-01'
FREEZE = BASE / 'frozen-r4/selection.json'
PROTOCOL = ROOT / 'docs/PREVIEW_REPAIR_PROTOCOL.md'
read = study.read
INDICES = [55, 62, 91, 63, 70, 95]

START = dict(startup_move_weight=.00003)
WIDTH = dict(light_duration_log_odds=0.)
QUIET = dict(no_pulse_prior=.7)
MOVE = dict(first_move_l1=.0001)
CHANGES = {
    0: ('R4', {}),
    1: ('起步', START),
    2: ('轻载脉宽', WIDTH),
    3: ('静默先验', QUIET),
    4: ('首步代价', MOVE),
    5: ('起步 + 脉宽 + 静默', START | WIDTH | QUIET),
    6: ('起步 + 脉宽 + 首步', START | WIDTH | MOVE),
    7: ('四项组合', START | WIDTH | QUIET | MOVE),
    8: ('起步 + 静默 + 首步', START | QUIET | MOVE),
}


def version():
    frozen = read(FREEZE)
    assert sha(FREEZE) == read(MARGIN / 'plan.json')['frozen_selection_sha256']
    study.assert_sources(frozen['source_sha256'])
    files = [PROTOCOL, FREEZE, Path(__file__), ROOT/'scripts/preview_repair_mpc.py',
             ROOT/'docs/FIVE_PERCENT_TARGET.json', MARGIN/'results.json', MARGIN/'plan.json',
             BASE/'duration-prior/full/results.json', BASE/'validation-r4/results.json']
    return frozen['source_sha256'] | {p.relative_to(ROOT).as_posix(): sha(p) for p in files}


def init_worker(root):
    study.OUT = root


def rank(records):
    scores = []
    for cid in sorted({r['candidate_id'] for r in records}):
        group = [r for r in records if r['candidate_id'] == cid]
        scores.append(dict(candidate_id=cid, cases=len(group), passes=sum(r['passed'] for r in group),
                           worst_nrmse=max((r['nrmse'] for r in group if r['nrmse'] is not None), default=None),
                           worst_variation=max((r['input_variation_rate'] for r in group
                                                if r['input_variation_rate'] is not None), default=None)))
    return sorted(scores, key=lambda s: (s['cases'] - s['passes'],
                  s['worst_nrmse'] if s['worst_nrmse'] is not None else math.inf,
                  s['worst_variation'] if s['worst_variation'] is not None else math.inf, s['candidate_id']))


def evaluate(root, phase, cases, ids, workers, sources, changes=CHANGES, **metadata):
    study.assert_sources(sources)
    source = read(FREEZE)
    hashes = [digest(input_payload(c['config'])) for c in cases]
    assert cases and ids and len(hashes) == len(set(hashes))
    folder = root / phase
    folder.mkdir()
    candidates = [dict(candidate_id=i, parameters=source['chosen']['parameters'] | changes[i][1]) for i in ids]
    jobs = study.jobs_for(folder, cases, [('preview', c['candidate_id'], c['parameters']) for c in candidates])
    random.Random(280121).shuffle(jobs)
    for job in jobs:
        if job['candidate_id'] == 0:
            job.update(factory_module=source['factory_module'], factory_class=source['factory_class'])
        else:
            job.update(factory_module='preview_repair_mpc', factory_class='PreviewRepairMPC')
    atomic_json(folder/'plan.json', dict(created=study.now(), cases=cases, expected_runs=len(jobs),
        input_sha256=hashes, candidates=candidates, labels={str(i): changes[i][0] for i in ids},
        environment=dict(python=platform.python_version(), numpy=numpy.__version__,
                         scipy=scipy.__version__, clarabel=clarabel.__version__),
        order=[Path(j['folder']).name for j in jobs], source_sha256=sources, **metadata))
    records = []
    with ProcessPoolExecutor(max_workers=min(workers, len(jobs)), initializer=init_worker, initargs=(root,)) as pool:
        for result in pool.map(worker, jobs):
            assert result['input_sha256'] == hashes[result['case_index']]
            records.append(result)
            if len(records) % 12 == 0 or len(records) == len(jobs):
                print(phase, len(records), '/', len(jobs), 'failed', sum(not r['passed'] for r in records), flush=True)
    atomic_json(folder/'results.json', records)
    assert {(r['candidate_id'], r['case_index']) for r in records} == {
        (cid, i) for cid in ids for i in range(len(cases))}
    study.assert_sources(sources)
    scores = rank(records)
    atomic_json(folder/'summary.json', dict(candidates=scores, results_sha256=sha(folder/'results.json'),
                                           plan_sha256=sha(folder/'plan.json')))
    print(phase, scores, flush=True)
    return records


def history():
    prior = []
    for name in ('duration-prior/full', 'validation-r4'):
        prior.extend(r for r in read(BASE/name/'results.json') if r['method'] == 'preview')
    assert len(prior) == 768
    return prior


def historical_case(row):
    config = read((BASE/row['trace_file']).with_name('config.json'))
    assert digest(input_payload(config)) == row['input_sha256']
    return dict(family=row['family'], config=config)


def screen_cases():
    prior = history()
    margin = read(MARGIN/'plan.json')['cases']
    others = [r for r in read(MARGIN/'results.json') if r['case_index'] not in INDICES]
    top = sorted(others, key=lambda r: -r['nrmse'])[:8]
    rows = sorted(prior, key=lambda r: -r['nrmse'])[:8] + sorted(prior, key=lambda r: -r['input_variation_rate'])[:4]
    return [margin[r['case_index']] for r in top] + [historical_case(r) for r in
            {r['input_sha256']: r for r in rows}.values()]


def qualify(root, workers, changes=CHANGES, extra_sources=None):
    sources = version() | (extra_sources or {})
    margin = read(MARGIN/'plan.json')['cases']
    root.mkdir()
    rows = evaluate(root, 'diagnosis', [margin[i] for i in INDICES], [i for i in changes if i],
                    workers, sources, changes, origin_indices=INDICES)
    ids = [r['candidate_id'] for r in rank(rows) if r['passes'] == r['cases']][:2]
    if not ids:
        print('No candidate passed diagnosis.', flush=True)
        return
    screen = evaluate(root, 'screen', screen_cases(), ids, workers, sources, changes)
    combined = rank([r for r in rows if r['candidate_id'] in ids] + screen)
    eligible = [r['candidate_id'] for r in combined if r['passes'] == r['cases']]
    atomic_json(root/'shortlist.json', dict(combined=combined, eligible=eligible))
    if not eligible:
        print('No candidate passed screening.', flush=True)


def regression(root, workers, changes=CHANGES):
    selected = read(root/'shortlist.json')['eligible'][0]
    sources = read(root/'diagnosis/plan.json')['source_sha256']
    study.assert_sources(sources)
    cases = read(MARGIN/'plan.json')['cases'] + [historical_case(r) for r in history()]
    assert len(cases) == 864
    evaluate(root, 'regression', cases, [selected], workers, sources, changes,
             shortlist_sha256=sha(root/'shortlist.json'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase', choices=['qualify', 'regression'])
    parser.add_argument('--workers', type=int, default=12)
    args = parser.parse_args()
    (qualify if args.phase == 'qualify' else regression)(OUT, args.workers)
