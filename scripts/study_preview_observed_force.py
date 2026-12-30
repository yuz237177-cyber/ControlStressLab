"""Run an observed-case diagnostic for force propagation across delayed measurements."""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import random

from controlstresslab.experiment import atomic_json, sha
from frozen_preview_evaluation import worker
import study_preview_tenth_second as study
from study_preview_weighted import jobs_for, score


def run(folder, cases, indices, spec, version):
    folder.mkdir()
    jobs = jobs_for(folder, cases, [(0, spec)], indices)
    random.Random(258021).shuffle(jobs)
    for job in jobs:
        job.update(factory_module='preview_observed_force_mpc', factory_class='PreviewObservedForceMPC')
    atomic_json(folder / 'plan.json', dict(created=study.now(), expected_runs=len(jobs), case_indices=indices,
        cases=[cases[index] for index in indices], candidates=[spec], source_sha256=version))
    records = []
    with ProcessPoolExecutor(max_workers=8) as pool:
        for result in pool.map(worker, jobs):
            records.append(result)
            if len(records) % 8 == 0 or len(records) == len(jobs):
                atomic_json(folder / 'results.json', records)
                print(folder.name, len(records), '/', len(jobs), 'failures', sum(not r['passed'] for r in records), flush=True)
    result = score(records, 0, spec)
    study.assert_sources(version)
    atomic_json(folder / 'summary.json', dict(runs=len(records), candidates=[result]))
    return result


def main():
    out = study.OUT / 'observed-force-hold'
    freeze = study.read(study.OUT / 'frozen-r3/selection.json')
    result = study.read(study.OUT / 'validation-r3/summary.json')
    assert result['preview_passes'] < result['preview_cases']
    cases = sum((study.read(study.OUT / phase / 'plan.json')['cases']
                 for phase in ('development', 'validation', 'validation-r2', 'validation-r3')), [])
    assert len(cases) == 596
    existing = study.read(study.OUT / 'onset-guard/screening/plan.json')['case_indices']
    indices = sorted(set(existing) | {424+136, 424+137, 424+138, 424+139})
    assert len(indices) == 52
    out.mkdir()
    version = dict(freeze['source_sha256'])
    for name in ('scripts/preview_observed_force_mpc.py', 'docs/PREVIEW_TENTH_OBSERVED_FORCE_PROTOCOL.md'):
        version[name] = sha(study.ROOT / name)
    version[Path(__file__).relative_to(study.ROOT).as_posix()] = sha(Path(__file__))
    study.assert_sources(version)
    for name in version:
        target = out / 'source' / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((study.ROOT / name).read_bytes())
    spec = dict(controller_type='observed_force_hold', parameters=freeze['chosen']['parameters'])
    screen = run(out / 'screening', cases, indices, spec, version)
    if screen['passes'] != len(indices):
        result = dict(eligible=False, screening=screen, full=None)
    else:
        full = run(out / 'full', cases, list(range(len(cases))), spec, version)
        result = dict(eligible=full['passes'] == len(cases), screening=screen, full=full)
    atomic_json(out / 'selection.json', dict(result, created=study.now(), source_sha256=version))


if __name__ == '__main__':
    main()
