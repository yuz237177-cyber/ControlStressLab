"""Finish missing runs from the interrupted, predeclared fixed-first-move screen."""
import json
from pathlib import Path
import random

import frozen_preview_evaluation as evaluator
import study_preview_tenth_second as study
import study_preview_weighted as common
from controlstresslab.experiment import atomic_json, sha


def main():
    phase = study.OUT / 'fixed-first-move'
    screen = phase / 'screening'
    if (phase / 'selection.json').exists():
        raise FileExistsError(phase / 'selection.json')
    plan = study.read(screen / 'plan.json')
    source = plan['source_sha256']
    study.assert_sources(source)
    specs = plan['candidates']
    cases = sum((study.read(study.OUT / name / 'plan.json')['cases']
                 for name in ('development', 'validation', 'validation-r2')), [])
    jobs = common.jobs_for(screen, cases, list(enumerate(specs)), plan['case_indices'])
    random.Random(253021).shuffle(jobs)
    before = study.read(screen / 'results.json')
    published = {r['trace_file']: r for r in before}
    records = {}
    missing = []
    abandoned = []
    interrupted = phase / 'interrupted-attempts'
    resume = phase / 'resume-2026-11-15'
    resume.mkdir(exist_ok=True)
    if not (resume / 'original-results.json').exists():
        (resume / 'original-results.json').write_bytes((screen / 'results.json').read_bytes())
    for job in jobs:
        run = Path(job['folder'])
        receipt = run / 'result.json'
        if receipt.is_file():
            r = study.read(receipt)
            expected = (run / 'trace.csv').relative_to(study.OUT).as_posix()
            assert r['trace_file'] == expected and sha(run / 'trace.csv') == r['trace_sha256']
            assert r['candidate_id'] == job['candidate_id'] and r['case_index'] == job['case_index']
            if expected in published:
                assert published[expected] == r
            records[job['folder']] = r
            continue
        if run.exists():
            interrupted.mkdir(exist_ok=True)
            target = interrupted / run.name
            suffix = 1
            while target.exists():
                suffix += 1
                target = interrupted / f'{run.name}-{suffix}'
            run.rename(target)
            abandoned.append(target.name)
        missing.append(job)
    assert set(published) <= {r['trace_file'] for r in records.values()}
    atomic_json(resume / 'plan.json', dict(created=study.now(), kept=len(records),
        missing=[Path(j['folder']).name for j in missing], partial_directories=abandoned))
    if missing:
        evaluator.execute(resume, missing, 'preview_fixed_first_move_mpc', 'PreviewFixedFirstMoveMPC')
    ordered = [study.read(Path(j['folder']) / 'result.json') for j in jobs]
    assert len(ordered) == plan['expected_runs']
    study.assert_sources(source)
    atomic_json(screen / 'results.json', ordered)
    scores = [common.score(ordered, i, spec) for i, spec in enumerate(specs)]
    selected = sorted((s for s in scores if s['passes'] == s['cases'] == 48),
                      key=lambda s: (s['worst_nrmse'], s['worst_variation'], s['candidate_id']))[:3]
    atomic_json(screen / 'summary.json', dict(runs=len(ordered), candidates=scores,
        selected_for_full_development=selected))
    if selected:
        full = phase / 'full'
        full.mkdir()
        atomic_json(full / 'plan.json', dict(created=study.now(), cases=cases,
            candidates=selected, expected_runs=424 * len(selected), source_sha256=source))
        jobs = common.jobs_for(full, cases, [(s['candidate_id'], s) for s in selected])
        random.Random(253022).shuffle(jobs)
        rows = evaluator.execute(full, jobs, 'preview_fixed_first_move_mpc', 'PreviewFixedFirstMoveMPC')
        scores_full = [common.score(rows, s['candidate_id'], {k: s[k] for k in ('controller_type', 'parameters')})
                       for s in selected]
        atomic_json(full / 'summary.json', dict(runs=len(rows), candidates=scores_full))
        eligible = [s for s in scores_full if s['passes'] == s['cases'] == 424]
        atomic_json(phase / 'selection.json', dict(eligible=bool(eligible),
            chosen=min(eligible, key=lambda s: (s['worst_nrmse'], s['worst_variation'], s['candidate_id'])) if eligible else None,
            created=study.now(), full_results_sha256=sha(full / 'results.json'), source_sha256=source))
    else:
        atomic_json(phase / 'selection.json', dict(eligible=False, chosen=None, created=study.now(),
            full_runs=0, futility_stop=True, source_sha256=source))
    print(json.dumps(scores), flush=True)


if __name__ == '__main__':
    main()
