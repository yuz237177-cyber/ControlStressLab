"""Resume the same planned full development after changing worker concurrency."""

from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
import random
import uuid

from controlstresslab.experiment import atomic_json, sha
from controlstresslab.tuning_protocol import digest, input_payload
from frozen_preview_evaluation import worker
import study_preview_tenth_second as study
from study_preview_weighted import jobs_for, score


def main():
    phase = study.OUT / 'onset-guard'
    full = phase / 'full'
    if (phase / 'selection.json').exists() or (full / 'summary.json').exists():
        raise FileExistsError('The full development phase has already completed')
    plan = study.read(full / 'plan.json')
    version = plan['source_sha256']
    study.assert_sources(version)
    specs = plan['candidates']
    jobs = jobs_for(full, plan['cases'], [(c['candidate_id'], c) for c in specs])
    random.Random(257022).shuffle(jobs)
    assert len(jobs) == plan['expected_runs']
    resume = phase / ('resume-full-' + uuid.uuid4().hex[:8])
    resume.mkdir()
    path = full / 'results.json'
    if path.exists():
        (resume / 'original-results.json').write_bytes(path.read_bytes())
    records = {}
    pending = []
    for job in jobs:
        folder = Path(job['folder'])
        receipt = folder / 'result.json'
        if receipt.exists():
            result = study.read(receipt)
            assert result['input_sha256'] == digest(input_payload(job['config']))
            assert result['candidate_id'] == job['candidate_id'] and result['case_index'] == job['case_index']
            assert result['parameters'] == job['parameters']
            assert result['trace_file'] == (folder / 'trace.csv').relative_to(study.OUT).as_posix()
            assert result['trace_sha256'] == sha(folder / 'trace.csv')
            records[job['folder']] = result
            continue
        if folder.exists():
            folder.rename(resume / folder.name)
        job.update(factory_module='preview_onset_guard_mpc', factory_class='PreviewOnsetGuardMPC')
        pending.append(job)
    if path.exists():
        original = study.read(resume / 'original-results.json')
        assert all(records[str((study.OUT / row['trace_file']).parent)] == row for row in original)
    complete = len(records)
    atomic_json(resume / 'plan.json', dict(created=study.now(), kept=complete, missing=len(pending),
        worker_count=12, original_plan_sha256=sha(full / 'plan.json'), resume_script_sha256=sha(Path(__file__))))
    print(f'Recovered {complete} complete trajectories. Replaying {len(pending)} missing runs.', flush=True)

    def write_results():
        ordered = [records[j['folder']] for j in jobs if j['folder'] in records]
        atomic_json(path, ordered)
        return ordered

    with ProcessPoolExecutor(max_workers=12) as pool:
        futures = {pool.submit(worker, job): job['folder'] for job in pending}
        for index, task in enumerate(as_completed(futures), start=1):
            records[futures[task]] = task.result()
            if index % 24 == 0 or index == len(pending):
                saved = write_results()
                print(f'Full {len(saved)} / {len(jobs)}. Fails {sum(not row["passed"] for row in saved)}.', flush=True)
    rows = write_results()
    assert len(rows) == len(jobs)
    study.assert_sources(version)
    scores = [score(rows, s['candidate_id'], {k: s[k] for k in ('controller_type', 'parameters')}) for s in specs]
    atomic_json(full / 'summary.json', dict(runs=len(rows), candidates=scores, all_source_hashes_match=True))
    eligible = [candidate for candidate in scores if candidate['passes'] == candidate['cases'] == 424]
    chosen = min(eligible, key=lambda s: (s['worst_nrmse'], s['worst_variation'], s['candidate_id'])) if eligible else None
    atomic_json(phase / 'selection.json', dict(eligible=bool(eligible), chosen=chosen, created=study.now(),
        full_results_sha256=sha(path), source_sha256=version))
    print('FULL', scores, flush=True)


if __name__ == '__main__':
    main()
