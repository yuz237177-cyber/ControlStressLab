"""Four fixed product presets on the registered breadth study inputs."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch
import argparse

from study_preview_breadth import OUT, PHASES, ROOT, locked, read, sha, study, atomic_json

NAMES = ['PI', 'PID_aw', 'TwoDOF_PID', 'LADRC']


def run(job):
    folder = Path(job['folder'])
    if folder.exists():
        record = read(folder/'result.json')
        assert sha(folder/'trace.csv') == record['trace_sha256']
        assert read(folder/'config.json') == job['config']
    else:
        controller = study.controller_for(job['method'], job['parameters'])
        # Reuse the established logger and metric calculation. Each worker runs one job at a time.
        with patch.object(study, 'OUT', OUT), patch.object(study, 'controller_for', lambda *_: controller):
            record = study.worker(job)
    assert all(record[key] == job[key] for key in ('parameters','method','case_index','candidate_id','family'))
    return record


def execute(design, name, workers):
    keys = PHASES if name == 'presets' else ('long',)
    cases = [v for phase in keys for v in design['cases'][phase]]
    presets = read(ROOT/'configs/experiment-second-order-nominal.json')['controllers']
    assert [p['name'] for p in presets] == NAMES
    assert all(v['config']['controllers'] == presets for v in cases)
    folder = OUT/name
    methods = [(p['name'], i+1, p['parameters']) for i, p in enumerate(presets)]
    jobs = study.jobs_for(folder, cases, methods)
    version = dict(design['source_sha256'])
    version[Path(__file__).resolve().relative_to(ROOT).as_posix()] = sha(Path(__file__))
    plan = dict(cases=cases, expected_runs=len(jobs), input_sha256=[c['input_sha256'] for c in cases],
                controllers=presets, design_sha256=sha(OUT/'design.json'), source_sha256=version,
                environment=design['environment'], purpose='development_only')
    if not folder.exists():
        folder.mkdir()
        atomic_json(folder/'plan.json', dict(created=study.now(), **plan))
    else:
        previous = read(folder/'plan.json')
        previous.pop('created')
        assert previous == plan
    records = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for row in pool.map(run, jobs):
            assert row['input_sha256'] == cases[row['case_index']]['input_sha256']
            records.append(row)
            if len(records) % 200 == 0 or len(records) == len(jobs):
                print(name, len(records), '/', len(jobs), flush=True)
    study.assert_sources(version)
    if (folder/'results.json').exists():
        assert read(folder/'results.json') == records
    else:
        atomic_json(folder/'results.json', records)
    for method in NAMES:
        group = [r for r in records if r['method'] == method]
        print(name, method, len(group), sum(r['status']=='completed' for r in group),
              sum(r['passed'] for r in group), max((r['nrmse'] or 0 for r in group)), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--workers', type=int, default=4)
    args = parser.parse_args()
    plan = locked()
    for stage in ('presets', 'presets_long'):
        execute(plan, stage, args.workers)
