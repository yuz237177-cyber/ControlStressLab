"""Run the predeclared observed regressions and two recovery diagnostics."""

from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from controlstresslab.experiment import atomic_json, sha
from frozen_preview_evaluation import worker
import study_preview_tenth_second as study
from study_preview_weighted import jobs_for, score


def evaluate(folder, jobs, candidates, version, cases=None):
    folder.mkdir()
    atomic_json(folder / 'plan.json', dict(created=study.now(), expected_runs=len(jobs),
        cases=cases, candidates=candidates, source_sha256=version))
    rows = []
    with ProcessPoolExecutor(max_workers=12) as pool:
        for job in jobs:
            job.update(factory_module='preview_confirmed_pulse_mpc', factory_class='PreviewConfirmedPulseMPC')
        tasks = [pool.submit(worker, job) for job in jobs]
        for task in as_completed(tasks):
            rows.append(task.result())
            if len(rows) % 12 == 0 or len(rows) == len(jobs):
                atomic_json(folder / 'results.json', rows)
                print(folder.name, len(rows), '/', len(jobs), flush=True)
    study.assert_sources(version)
    return rows


def main():
    output = study.OUT / 'confirmed-pulse'
    output.mkdir()
    freeze = study.read(study.OUT / 'frozen-r3/selection.json')
    version = dict(freeze['source_sha256'])
    for name in ('scripts/preview_confirmed_pulse_mpc.py', 'docs/PREVIEW_TENTH_CONFIRMED_PULSE_PROTOCOL.md',
                 Path(__file__).relative_to(study.ROOT).as_posix()):
        version[name] = sha(study.ROOT / name)
    for name in version:
        target = output / 'source' / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((study.ROOT / name).read_bytes())
    cases = sum((study.read(study.OUT / phase / 'plan.json')['cases']
                 for phase in ('development', 'validation', 'validation-r2', 'validation-r3')), [])
    strong = study.read(study.OUT / 'onset-guard/screening/plan.json')['case_indices']
    # Start with the observed counterexamples, then retain the full paired screen.
    indices = [561, 560, 562, 563] + strong
    assert len(set(indices)) == 52
    candidates = [dict(controller_type='confirmed_pulse', parameters=dict(freeze['chosen']['parameters'],
                   end_evidence_threshold=threshold)) for threshold in (.009, .014)]
    folder = output / 'screening'
    rows = evaluate(folder, jobs_for(folder, cases, list(enumerate(candidates)), indices), candidates,
                    version, [cases[i] for i in indices])
    summary = [score(rows, i, candidate) for i, candidate in enumerate(candidates)]
    atomic_json(folder / 'summary.json', dict(runs=len(rows), candidates=summary))
    print(summary, flush=True)

    long = study.read(study.OUT / 'long-r3/plan.json')['cases']
    folder = output / 'recovery-diagnostic'
    chosen = min(enumerate(summary), key=lambda item: (-item[1]['passes'], item[1]['worst_nrmse']))
    job_specs = [(chosen[0], candidates[chosen[0]])]
    indices = [3, 11]
    rows = evaluate(folder, jobs_for(folder, long, job_specs, indices), candidates, version, [long[i] for i in indices])
    atomic_json(folder / 'summary.json', dict(runs=len(rows), recovery_passes=sum(r['long_recovery_passed'] for r in rows),
        worst_tail_error=max(r['tail_max_error'] for r in rows)))


if __name__ == '__main__':
    main()
