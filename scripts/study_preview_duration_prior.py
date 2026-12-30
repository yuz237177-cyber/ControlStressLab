"""Compare two duration priors against the observed development regressions."""

from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from controlstresslab.experiment import atomic_json, sha
from frozen_preview_evaluation import worker
import study_preview_tenth_second as study
from study_preview_weighted import jobs_for, score


def evaluate(folder, jobs, candidates, version):
    folder.mkdir()
    atomic_json(folder / 'plan.json', dict(created=study.now(), expected_runs=len(jobs),
        case_indices=sorted({job['case_index'] for job in jobs}), candidates=candidates, source_sha256=version))
    for job in jobs:
        job.update(factory_module='preview_duration_prior_mpc', factory_class='PreviewDurationPriorMPC')
    rows = []
    with ProcessPoolExecutor(max_workers=12) as pool:
        tasks = [pool.submit(worker, job) for job in jobs]
        for task in as_completed(tasks):
            rows.append(task.result())
            if len(rows) % 12 == 0 or len(rows) == len(jobs):
                atomic_json(folder / 'results.json', rows)
                print(folder.name, len(rows), '/', len(jobs), flush=True)
    study.assert_sources(version)
    return rows


def main():
    output = study.OUT / 'duration-prior'
    output.mkdir()
    freeze = study.read(study.OUT / 'frozen-r3/selection.json')
    version = dict(freeze['source_sha256'])
    for name in ('scripts/preview_duration_prior_mpc.py', 'docs/PREVIEW_TENTH_DURATION_PRIOR_PROTOCOL.md',
                 Path(__file__).relative_to(study.ROOT).as_posix()):
        version[name] = sha(study.ROOT / name)
    for name in version:
        target = output / 'source' / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((study.ROOT / name).read_bytes())
    cases = sum((study.read(study.OUT / phase / 'plan.json')['cases']
                 for phase in ('development', 'validation', 'validation-r2', 'validation-r3')), [])
    strong = study.read(study.OUT / 'onset-guard/screening/plan.json')['case_indices']
    indices = [561, 560, 562, 563] + strong
    assert len(set(indices)) == 52 and len(cases) == 596
    candidates = [dict(controller_type='duration_prior', parameters=dict(freeze['chosen']['parameters'],
        duration_log_odds=tilt)) for tilt in (8., 16.)]
    folder = output / 'screening'
    rows = evaluate(folder, jobs_for(folder, cases, list(enumerate(candidates)), indices), candidates, version)
    summaries = [score(rows, i, candidate) for i, candidate in enumerate(candidates)]
    atomic_json(folder / 'summary.json', dict(runs=len(rows), candidates=summaries))
    print(summaries, flush=True)
    eligible = [s for s in summaries if s['passes'] == s['cases'] == 52]
    if not eligible:
        atomic_json(output / 'selection.json', dict(eligible=False, stage='screening'))
        return
    folder = output / 'full'
    selected = [(s['candidate_id'], candidates[s['candidate_id']]) for s in eligible]
    rows = evaluate(folder, jobs_for(folder, cases, selected), eligible, version)
    summaries = [score(rows, i, candidate) for i, candidate in selected]
    atomic_json(folder / 'summary.json', dict(runs=len(rows), candidates=summaries))
    eligible = [s for s in summaries if s['passes'] == s['cases'] == 596]
    atomic_json(output / 'selection.json', dict(eligible=bool(eligible), stage='full', candidates=eligible))


if __name__ == '__main__':
    main()
