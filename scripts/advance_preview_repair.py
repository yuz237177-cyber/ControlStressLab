"""Freeze a fully qualified repair, then run paired untouched inputs and long recovery."""
import argparse
from copy import deepcopy
import itertools
from pathlib import Path
import platform

import clarabel
import numpy
import scipy

from study_preview_repair import (BASE, FREEZE, MARGIN, ROOT, atomic_json, digest, input_payload,
                                  rank, read, sha, study)
from study_preview_repair_02 import OUT as PREVIOUS
from study_preview_persistence import OUT, evaluate


def checked_phase(root, phase):
    folder = root/phase
    plan = read(folder/'plan.json')
    study.assert_sources(plan['source_sha256'])
    assert plan['environment'] == dict(python=platform.python_version(), numpy=numpy.__version__,
                                       scipy=scipy.__version__, clarabel=clarabel.__version__)
    audit = read(folder/'independent-raw-audit.json')
    assert audit['passed'] and audit['records'] == plan['expected_runs']
    for name, expected in audit['audit_sha256'].items():
        assert sha(ROOT/'scripts'/name) == expected, name
    for name, expected in audit['files_sha256'].items():
        assert sha(root/name) == expected, name
    rows = read(folder/'results.json')
    assert len(rows) == plan['expected_runs']
    return plan, rows


def observed_index(root):
    observed = read(BASE/'frozen-r4/observed-input-index.json')
    for phase in (BASE/'validation-r4', BASE/'long-r4', MARGIN, root/'regression'):
        for h in read(phase/'plan.json')['input_sha256']:
            observed.setdefault(h, phase.relative_to(ROOT).as_posix())
    return observed


def selection_sources(plan):
    sources = plan['source_sha256'].copy()
    for path in (Path(__file__), ROOT/'scripts/audit_preview_repair.py', ROOT/'scripts/audit_preview_persistence.py',
                 ROOT/'scripts/audit_preview_tenth_second.py', ROOT/'scripts/audit_preview_convex.py'):
        sources[path.relative_to(ROOT).as_posix()] = sha(path)
    return sources


def checked_selection(root):
    """Tie the exact factory, coefficients and environment back to audited development."""
    selection = read(root/'frozen/selection.json')
    versions = {f'{phase}/{file}': sha(root/phase/file) for phase in ('diagnosis', 'screen', 'regression')
                for file in ('plan.json', 'results.json', 'independent-raw-audit.json')}
    assert selection['development_sha256'] == versions
    plan = read(root/'regression/plan.json')
    rows = read(root/'regression/results.json')
    audit = read(root/'regression/independent-raw-audit.json')
    assert audit['passed'] and len(rows) == audit['records'] == 864
    for file in ('regression/plan.json', 'regression/results.json'):
        assert versions[file] == audit['files_sha256'][file]
    assert all(r['candidate_id'] == 20 and r['passed'] and r['controller']['type'] == 'PreviewPersistenceMPC'
               and r['parameters'] == rows[0]['parameters'] for r in rows)
    assert selection['chosen'] == dict(rank(rows)[0], parameters=rows[0]['parameters'])
    assert selection['factory_module'] == 'preview_persistence_mpc'
    assert selection['factory_class'] == 'PreviewPersistenceMPC'
    assert selection['environment'] == plan['environment']
    assert selection['source_sha256'] == selection_sources(plan)
    assert selection['frozen_baseline_sha256'] == sha(FREEZE)
    study.assert_sources(selection['source_sha256'])
    prior = root/'frozen/observed-input-index.json'
    assert sha(prior) == selection['prior_index_sha256'] and read(prior) == observed_index(root)
    return selection


def freeze(root):
    plans, rows = {}, {}
    for phase in ('diagnosis', 'screen', 'regression'):
        plans[phase], rows[phase] = checked_phase(root, phase)
    chosen_phase = plans['regression']
    assert all(p['source_sha256'] == chosen_phase['source_sha256'] for p in plans.values())
    screened = {r['candidate_id'] for r in rows['screen']}
    shortlist = rank([r for r in rows['diagnosis'] if r['candidate_id'] in screened] + rows['screen'])
    assert shortlist == read(root/'shortlist.json')['combined']
    qualifying = plans['diagnosis']['input_sha256'] + plans['screen']['input_sha256']
    assert shortlist[0]['cases'] == shortlist[0]['passes'] == len(set(qualifying)) == len(qualifying)
    assert len(qualifying) == 27
    prior = PREVIOUS/'regression/results.json'
    assert sha(prior) == plans['screen']['previous_results_sha256']
    assert all(r['input_sha256'] in qualifying for r in read(prior) if not r['passed'])
    cid = shortlist[0]['candidate_id']
    assert cid == 20 and all(r['candidate_id'] == cid and r['passed'] for r in rows['regression'])
    expected = {r['input_sha256'] for directory in (MARGIN, BASE/'duration-prior/full', BASE/'validation-r4')
                for r in read(directory/'results.json') if r['method'] == 'preview'}
    assert len(rows['regression']) == len(expected) == 864
    assert set(chosen_phase['input_sha256']) == expected
    replay = {r['input_sha256']: r for r in rows['regression']}
    for r in rows['diagnosis'] + rows['screen']:
        if r['candidate_id'] == cid:
            verified = replay[r['input_sha256']]
            assert verified['parameters'] == r['parameters'] and verified['trace_sha256'] == r['trace_sha256']
    folder = root/'frozen'
    folder.mkdir()
    sources = selection_sources(chosen_phase)
    for name, expected_sha in sources.items():
        if name.startswith('outputs/'):
            continue
        dest = folder/'source'/name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes((ROOT/name).read_bytes())
        assert sha(dest) == expected_sha
    atomic_json(folder/'observed-input-index.json', observed_index(root))
    chosen = rank(rows['regression'])[0] | dict(parameters=rows['regression'][0]['parameters'])
    snapshot = dict(created=study.now(), chosen=chosen, factory_module='preview_persistence_mpc',
                    factory_class='PreviewPersistenceMPC', source_sha256=sources, environment=chosen_phase['environment'],
                    frozen_baseline_sha256=sha(FREEZE), shortlist=shortlist, development_trace_replays=len(qualifying),
                    prior_index_sha256=sha(folder/'observed-input-index.json'),
                    development_sha256={f'{phase}/{file}': sha(root/phase/file) for phase in plans
                        for file in ('plan.json', 'results.json', 'independent-raw-audit.json')},
                    unseen_design_not_generated_yet=True, reference_only_preview=True, disturbance_preview=False)
    atomic_json(folder/'selection.json', snapshot)
    checked_selection(root)
    print('Frozen', chosen, sha(folder/'selection.json'), flush=True)


def new_cases():
    cases = []
    for block in range(4):
        cases.extend(study.space_filling(32, 283101 + block, 284001 + 32*block))
    cases.extend(study.corners(283991))
    for i, (m, delay) in enumerate(itertools.product((.5, 1.15, 1.8), (0., .02, .06, .1))):
        cases.append(dict(family='no_load', config=study.case(m, delay, 0., 1.2, .6, 284201+i)))
    physical = read(MARGIN/'plan.json')['cases'][:12]
    for seed in range(281101, 281109):
        for item in physical:
            c = deepcopy(item['config'])
            c['conditions']['seed'] = seed
            cases.append(dict(family='noise_retest_'+item['family'], config=c))
    long = [dict(family='long_pulse', config=study.case(m, delay, a, 7.8, 2.4, 285001+i, 120.))
            for i, (m, delay, a) in enumerate(itertools.product((.5, 1.8), (0., .1), (-2., 2.)))]
    long.extend(dict(family='long_no_load', config=study.case(m, delay, 0., 1.2, .6, 285101+i, 120.))
                for i, (m, delay) in enumerate(itertools.product((.5, 1.8), (0., .1))))
    assert len(cases) == 268 and len(long) == 12
    return cases, long


def launch(root, phase, workers):
    path = root/'frozen/selection.json'
    selection = checked_selection(root)
    assert selection['environment'] == dict(python=platform.python_version(), numpy=numpy.__version__,
                                             scipy=scipy.__version__, clarabel=clarabel.__version__)
    prior = path.with_name('observed-input-index.json')
    assert sha(prior) == selection['prior_index_sha256']
    observed = read(prior)
    cases, long = new_cases()
    hashes = [digest(input_payload(item['config'])) for item in cases + long]
    assert not set(hashes).intersection(observed) and len(set(hashes)) == 280
    chosen = selection['chosen']
    cid = chosen['candidate_id']
    variants = {cid: ('冻结候选', chosen['parameters']), 0: ('R4', {})}
    result = evaluate(root, phase, cases if phase == 'fresh' else long,
                      [cid, 0] if phase == 'fresh' else [cid], workers, selection['source_sha256'], variants,
                      frozen_selection_sha256=sha(path), prior_input_count=len(observed), all_inputs_distinct=True)
    if phase == 'long':
        print('Recovered', sum(long_pass(r) for r in result), '/', len(result), flush=True)


def long_pass(row):
    return (row['long_recovery_passed'] and row['input_variation_rate'] <= 2.
            and row['metrics']['saturation_fraction'] <= .1 and not row['solver_unsuccessful_steps']
            and row['maximum_projected_gradient'] <= 1e-7)


def receipt(root):
    path = root/'frozen/selection.json'
    frozen = checked_selection(root)
    observed = set(read(path.with_name('observed-input-index.json')))
    cid = frozen['chosen']['candidate_id']
    phases = {}
    for phase, design in zip(('fresh', 'long'), new_cases()):
        plan, rows = checked_phase(root, phase)
        assert plan['environment'] == frozen['environment'] and plan['source_sha256'] == frozen['source_sha256']
        assert plan['frozen_selection_sha256'] == sha(path)
        assert plan['cases'] == design
        assert [digest(input_payload(item['config'])) for item in design] == plan['input_sha256']
        assert not observed.intersection(plan['input_sha256'])
        observed.update(plan['input_sha256'])
        assert {r['candidate_id'] for r in rows} == ({0, cid} if phase == 'fresh' else {cid})
        for r in rows:
            original = read(FREEZE)['chosen'] if r['candidate_id'] == 0 else frozen['chosen']
            assert r['parameters'] == original['parameters']
        phases[phase] = rows
    records = phases['fresh']
    new = [r for r in records if r['candidate_id'] == cid]
    baseline = {r['input_sha256']: r for r in records if r['candidate_id'] == 0}
    passed = all(r['passed'] for r in new) and all(map(long_pass, phases['long']))
    receipt = dict(finite_study_passed=passed, frozen_selection_sha256=sha(path),
                   paired=rank(records), ordinary=rank([r for r in records if r['case_index'] < 172]),
                   noise_retest=rank([r for r in records if r['case_index'] >= 172]),
                   improved=sum(r['nrmse'] < baseline[r['input_sha256']]['nrmse'] for r in new),
                   regressed=sum(r['nrmse'] > baseline[r['input_sha256']]['nrmse'] for r in new),
                   new_failures=[r['trace_file'] for r in new if not r['passed']],
                   baseline_failures=[r['trace_file'] for r in baseline.values() if not r['passed']],
                   long_failures=[r['trace_file'] for r in phases['long'] if not long_pass(r)],
                   long_recovery_passes=sum(map(long_pass, phases['long'])),
                   worst_tail_error=max(r['tail_max_error'] for r in phases['long']),
                   audit_sha256={k: sha(root/k/'independent-raw-audit.json') for k in phases})
    dest = path.with_name('validation-receipt.json')
    if dest.exists():
        assert read(dest) == receipt
    else:
        atomic_json(dest, receipt)
    print(receipt, flush=True)


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Run without -O to keep integrity checks enabled.')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=['freeze', 'fresh', 'long', 'receipt'])
    parser.add_argument('--workers', type=int, default=16)
    args = parser.parse_args()
    root = OUT
    if args.stage == 'freeze':
        freeze(root)
    elif args.stage == 'receipt':
        receipt(root)
    else:
        launch(root, args.stage, args.workers)
