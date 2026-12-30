"""Restore duration evidence while holding the C12 action cost fixed."""
import argparse
from pathlib import Path

from study_preview_repair import (ROOT, MARGIN, CHANGES, INDICES, atomic_json, evaluate, rank, read,
                                  regression, screen_cases, digest, input_payload, sha, version, study)
from study_preview_repair_02 import OUT as PREVIOUS, VARIANTS as SECOND

OUT = ROOT/'outputs/preview-repair-03'
VARIANTS = {0: CHANGES[0]}
for cid, slope in enumerate((6., 7., 8.), 17):
    VARIANTS[cid] = (f'轻载脉宽系数 {slope:g}', dict(SECOND[12][1], light_duration_log_odds=slope))


def diagnose(workers):
    sources = version()
    for path in (Path(__file__), ROOT/'scripts/study_preview_repair_02.py',
                 ROOT/'docs/PREVIEW_REPAIR_03_PROTOCOL.md', ROOT/'docs/PREVIEW_REPAIR_02_PROTOCOL.md'):
        sources[path.relative_to(ROOT).as_posix()] = sha(path)
    margin = read(MARGIN/'plan.json')['cases']
    OUT.mkdir()
    evaluate(OUT, 'diagnosis', [margin[i] for i in INDICES], list(VARIANTS)[1:],
             workers, sources, VARIANTS, origin_indices=INDICES)


def screen(workers):
    plan = read(OUT/'diagnosis/plan.json')
    rows = read(OUT/'diagnosis/results.json')
    ids = [r['candidate_id'] for r in rank(rows) if r['passes'] == r['cases']]
    if not ids:
        print('No candidate passed diagnosis.')
        return
    prior = PREVIOUS/'regression'
    old = read(prior/'results.json')
    assert len(old) == 864
    extension = {r['input_sha256']:read((PREVIOUS/r['trace_file']).with_name('config.json'))
                 for r in old if not r['passed']}
    base = screen_cases()
    known = set(plan['input_sha256']) | {digest(input_payload(r['config'])) for r in base}
    assert extension
    for key, cfg in sorted(extension.items()):
        assert digest(input_payload(cfg)) == key
        if key not in known:
            base.append(dict(family='previous_failure', config=cfg))
    screened = evaluate(OUT, 'screen', base, ids, workers, plan['source_sha256'], VARIANTS,
                        previous_results_sha256=sha(prior/'results.json'))
    combined = rank([r for r in rows if r['candidate_id'] in ids] + screened)
    eligible = [r['candidate_id'] for r in combined if r['passes'] == r['cases']]
    atomic_json(OUT/'shortlist.json', dict(combined=combined, eligible=eligible))
    print('Eligible:', eligible, flush=True)
    if eligible:
        regression(OUT, workers, VARIANTS)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase', choices=['diagnose', 'screen'])
    parser.add_argument('--workers', type=int, default=16)
    args = parser.parse_args()
    (diagnose if args.phase == 'diagnose' else screen)(args.workers)
