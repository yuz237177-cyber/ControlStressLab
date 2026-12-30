"""Follow-up development study retaining the R4 quadratic startup cost."""

import argparse
from pathlib import Path

from study_preview_repair import (ROOT, MARGIN, CHANGES, INDICES, atomic_json, evaluate,
                                  rank, read, regression, screen_cases, sha, version)

OUT = ROOT/'outputs/preview-repair-02'
GRID = [(3., .03), (3., .30), (2.5, .10), (2., .10), (1.5, .10), (1., .03), (2., .03), (2., .30)]
VARIANTS = {0: CHANGES[0]}
for i, (penalty, prior) in enumerate(GRID, 9):
    VARIANTS[i] = (f'首步 {penalty:g} × 10⁻⁴ · 静默 {prior:g}',
                   dict(first_move_l1=round(penalty * .0001, 8), no_pulse_prior=prior, light_duration_log_odds=4.))


def qualify(workers):
    sources = version()
    for p in (Path(__file__), ROOT / 'docs/PREVIEW_REPAIR_02_PROTOCOL.md'):
        sources[p.relative_to(ROOT).as_posix()] = sha(p)
    margin = read(MARGIN/'plan.json')['cases']
    OUT.mkdir()
    rows = evaluate(OUT, 'diagnosis', [margin[i] for i in INDICES], list(VARIANTS)[1:],
                    workers, sources, VARIANTS, origin_indices=INDICES)
    ids = [r['candidate_id'] for r in rank(rows) if r['passes'] == r['cases']]
    if not ids:
        print('No candidate passed diagnosis.', flush=True)
        return
    screen = evaluate(OUT, 'screen', screen_cases(), ids, workers, sources, VARIANTS)
    combined = rank([r for r in rows if r['candidate_id'] in ids] + screen)
    eligible = [r['candidate_id'] for r in combined if r['passes'] == r['cases']]
    atomic_json(OUT/'shortlist.json', dict(combined=combined, eligible=eligible))
    print('Eligible:', eligible, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase', choices=['qualify', 'regression'])
    parser.add_argument('--workers', type=int, default=16)
    args = parser.parse_args()
    if args.phase == 'qualify':
        qualify(args.workers)
    else:
        regression(OUT, args.workers, VARIANTS)
