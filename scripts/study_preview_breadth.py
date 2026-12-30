"""Ninth study. Lock the entire paired design, then run unchanged preview controllers."""
import argparse
from itertools import product
from pathlib import Path
from unittest.mock import patch

import study_preview_evidence_guard as eight
from study_preview_repair import ROOT, study, atomic_json, digest, input_payload, read, sha

OLD = eight.OUT
OUT = ROOT / 'outputs/preview-breadth-09'
PROTOCOL = ROOT / 'docs/PREVIEW_BREADTH_09_PROTOCOL.md'
PHASES = ('grid', 'edges', 'dose', 'noise')
ORDER = ('noise', 'factor', 'edges', 'dose', 'grid', 'long')
FACTOR = [41, 44, 45, 46, 47, 50, 51]
PAIR = [34, 14546]


def matrix():
    masses = (.5, .725, 1.8)
    forces = (-2., -.55, 0., 2.)
    plans = {
        'grid': ((.5, .7, .825, 1.15, 1.475, 1.6, 1.8), range(6),
                 (-2., -1.25, -.5, 0., .5, 1.25, 2.), (6.,), (1.2,), (331001,)),
        'edges': ((.7875, .8, .8125, .825, .8375, 1.4625, 1.475, 1.4875, 1.5, 1.5125),
                  (5,), (-2., -.55, 0., .55, 2.), (6.2,), (2.2,), (331201, 331202)),
        'dose': ((.5, .725), (5,), (-.3, -.55, -.75, -.95, -2.),
                 (1.2, 3.6, 5.6, 6.4, 7.2, 7.8), (.6, 1.5, 2.4), (331101,)),
        'noise': (masses, (5,), forces, (6.8,), (2.,), range(331301, 331309)),
        'long': (masses, (5,), forces, (6.8,), (2.,), (331401,)),
    }
    seq = {}
    index = 0
    for phase, axes in plans.items():
        seq[phase] = []
        for m, d, a, s, w, seed in product(*axes):
            c = study.case(m, d/50, a, s, w, seed, 120. if phase == 'long' else 12.)
            seq[phase].append(dict(family=phase, global_index=index, config=c,
                                   input_sha256=digest(input_payload(c))))
            index += 1
    assert list(map(len, seq.values())) == [294, 100, 180, 96, 12]
    seq['factor'] = [c for c in seq['noise'] if c['config']['conditions']['seed'] <= 331302]
    assert len(seq['factor']) == 24
    return seq


def locked():
    version = eight.sources()
    assert version == read(OLD/'regression/plan.json')['source_sha256']
    assert read(OLD/'delivery-checks.json')['checks_passed']
    study.assert_sources(version)
    files = [Path(__file__).resolve(), PROTOCOL, OLD/'delivery-checks.json',
             OLD/'observed-after-validation.json', OLD/'development-metrics.csv',
             OLD/'regression/plan.json', ROOT/'scripts/audit_preview_evidence_guard.py',
             ROOT/'scripts/check_preview_guard_gap.py', ROOT/'scripts/audit_preview_tenth_second.py']
    version.update({p.relative_to(ROOT).as_posix(): sha(p) for p in files})
    previous = read(OLD/'observed-after-validation.json')
    cases = matrix()
    keys = [c['input_sha256'] for p in (*PHASES, 'long') for c in cases[p]]
    assert len(previous) == 5268 and len(set(keys)) == 682 and set(previous).isdisjoint(keys)
    design = dict(source_sha256=version, environment=eight.environment(), cases=cases,
                  previous_count=len(previous), status='development_only', expected_runs=4260,
                  preview_ids=PAIR, factor_ids=FACTOR, order=list(ORDER))
    OUT.mkdir(exist_ok=True)
    if not (OUT/'design.json').exists():
        assert not list(OUT.iterdir())
        (OUT/'protocol.md').write_bytes(PROTOCOL.read_bytes())
        atomic_json(OUT/'design.json', dict(created=study.now(), **design))
        atomic_json(OUT/'registration.json', dict(design_sha256=sha(OUT/'design.json'),
            protocol_sha256=sha(PROTOCOL), previous_count=len(previous),
            new_distinct=682, overlap=0, validation=False))
    current = read(OUT/'design.json')
    current.pop('created')
    assert current == design and sha(OUT/'protocol.md') == sha(PROTOCOL)
    assert read(OUT/'registration.json')['design_sha256'] == sha(OUT/'design.json')
    return design


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--workers', type=int, default=16)
    parser.add_argument('--only', choices=(*ORDER, 'lock'))
    args = parser.parse_args()
    design = locked()
    print('Registered', sha(OUT/'design.json'), '682 distinct new inputs, development only', flush=True)
    with patch.object(eight, 'OUT', OUT):
        for phase in ORDER:
            if args.only and args.only != phase:
                continue
            ids = FACTOR if phase == 'factor' else PAIR
            eight.evaluate(phase, design['cases'][phase], ids, args.workers, design['source_sha256'],
                           design_sha256=sha(OUT/'design.json'), purpose='development_only')


if __name__ == '__main__':
    main()
