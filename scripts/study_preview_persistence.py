"""Single-candidate sustained-evidence study. Reuse all predeclared R4 cases."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import platform
import random

import clarabel
import numpy
import scipy

from study_preview_repair import (ROOT, FREEZE, MARGIN, atomic_json, digest, historical_case, history,
                                  init_worker, input_payload, rank, read, sha, study, version, worker)
from study_preview_repair_02 import OUT as SECOND, VARIANTS
from study_preview_repair_03 import OUT as THIRD

OUT = ROOT/'outputs/preview-repair-04'
PARAMS = dict(VARIANTS[12][1], persistence_samples=45, persistence_force=1., persistent_duration_log_odds=8.)
LABELS = {20: ('持续证据', PARAMS), 0: ('R4', {})}


def sources():
    files = [Path(__file__), ROOT/'scripts/preview_persistence_mpc.py',
             ROOT/'scripts/study_preview_repair_02.py', ROOT/'scripts/study_preview_repair_03.py',
             SECOND/'regression/results.json', THIRD/'diagnosis/plan.json', THIRD/'screen/plan.json']
    files.extend(ROOT/f'docs/PREVIEW_REPAIR_0{i}_PROTOCOL.md' for i in (2, 3, 4))
    return version() | {p.relative_to(ROOT).as_posix(): sha(p) for p in files}


def evaluate(root, phase, cases, ids, workers, sources, changes=LABELS, **metadata):
    """Use the archived simulation loop, with an explicit factory per arm."""
    study.assert_sources(sources)
    source = read(FREEZE)
    hashes = [digest(input_payload(c['config'])) for c in cases]
    assert cases and ids and len(hashes) == len(set(hashes))
    folder = root/phase
    folder.mkdir()
    candidates = [dict(candidate_id=i, parameters=source['chosen']['parameters'] | changes[i][1]) for i in ids]
    jobs = study.jobs_for(folder, cases, [('preview', c['candidate_id'], c['parameters']) for c in candidates])
    random.Random(280121).shuffle(jobs)
    for job in jobs:
        if job['candidate_id'] == 0:
            job.update(factory_module=source['factory_module'], factory_class=source['factory_class'])
        else:
            job.update(factory_module='preview_persistence_mpc', factory_class='PreviewPersistenceMPC')
    atomic_json(folder/'plan.json', dict(created=study.now(), cases=cases, expected_runs=len(jobs),
        input_sha256=hashes, candidates=candidates, labels={str(i): changes[i][0] for i in ids},
        environment=dict(python=platform.python_version(), numpy=numpy.__version__,
                         scipy=scipy.__version__, clarabel=clarabel.__version__),
        order=[Path(j['folder']).name for j in jobs], source_sha256=sources, **metadata))
    rows = []
    with ProcessPoolExecutor(max_workers=min(workers, len(jobs)), initializer=init_worker, initargs=(root,)) as pool:
        for result in pool.map(worker, jobs):
            assert result['input_sha256'] == hashes[result['case_index']]
            rows.append(result)
            if len(rows) % 36 == 0 or len(rows) == len(jobs):
                print(phase, len(rows), '/', len(jobs), 'failed', sum(not r['passed'] for r in rows), flush=True)
    atomic_json(folder/'results.json', rows)
    assert {(r['candidate_id'], r['case_index']) for r in rows} == {
        (cid, i) for cid in ids for i in range(len(cases))}
    study.assert_sources(sources)
    scores = rank(rows)
    atomic_json(folder/'summary.json', dict(candidates=scores, results_sha256=sha(folder/'results.json'),
                                           plan_sha256=sha(folder/'plan.json')))
    print(phase, scores, flush=True)
    return rows


def develop(workers):
    version_map = sources()
    diagnosis = read(THIRD/'diagnosis/plan.json')
    screen = read(THIRD/'screen/plan.json')
    assert len(diagnosis['cases']) == 6 and len(screen['cases']) == 21
    OUT.mkdir()
    rows = evaluate(OUT, 'diagnosis', diagnosis['cases'], [20], workers, version_map,
                    origin_indices=diagnosis['origin_indices'])
    rows += evaluate(OUT, 'screen', screen['cases'], [20], workers, version_map,
                     previous_results_sha256=screen['previous_results_sha256'])
    eligible = [20] if all(r['passed'] for r in rows) else []
    atomic_json(OUT/'shortlist.json', dict(combined=rank(rows), eligible=eligible))
    if eligible:
        cases = read(MARGIN/'plan.json')['cases'] + [historical_case(r) for r in history()]
        assert len(cases) == 864
        evaluate(OUT, 'regression', cases, eligible, workers, version_map,
                 shortlist_sha256=sha(OUT/'shortlist.json'))


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Source and input integrity checks require assertions')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers', type=int, default=16)
    develop(parser.parse_args().workers)
