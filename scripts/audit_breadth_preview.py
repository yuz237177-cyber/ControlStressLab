"""Run the independent 3.9 physics and controller auditor on the registered study."""
from concurrent.futures import ProcessPoolExecutor
import argparse
from pathlib import Path
import sys
import time

import audit_preview_evidence_guard as auditor
from check_preview_guard_gap import check

OUT = Path(__file__).resolve().parents[1]/'outputs/preview-breadth-09'


def audit_stage(name, workers, wait):
    folder = OUT/name
    deadline = time.monotonic() + wait
    while not (folder/'summary.json').exists():
        if time.monotonic() >= deadline:
            raise TimeoutError(str(folder))
        time.sleep(12)
    design = auditor.read(OUT/'design.json')
    plan = auditor.read(folder/'plan.json')
    assert plan['design_sha256'] == auditor.sha(OUT/'design.json')
    assert plan['cases'] == design['cases'][name]
    expected = design['factor_ids' if name == 'factor' else 'preview_ids']
    assert [c['candidate_id'] for c in plan['candidates']] == expected
    assert plan['input_sha256'] == [c['input_sha256'] for c in plan['cases']]
    result = auditor.audit(folder, workers)
    print(name, {k: result[k] for k in ('records', 'passed', 'causal_prefix_pairs',
          'max_physical_error', 'max_sampled_epigraph_KKT','max_extra_posterior_error')}, flush=True)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        check(folder, pool)


if __name__ == '__main__':
    if not __debug__ or sys.version_info[:3] != (3, 9, 13):
        raise RuntimeError('Independent 3.9.13 interpreter with assertions required')
    parser = argparse.ArgumentParser()
    parser.add_argument('stages', nargs='*')
    parser.add_argument('--workers', type=int, default=4)
    parser.add_argument('--wait', type=int, default=0, help='Maximum seconds per stage')
    args = parser.parse_args()
    order = auditor.read(OUT/'design.json')['order']
    assert set(args.stages) <= set(order)
    for name in args.stages or order:
        audit_stage(name, args.workers, args.wait)
