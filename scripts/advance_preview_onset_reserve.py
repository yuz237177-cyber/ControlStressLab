"""Verify predeclared development, freeze one reserve policy, then validate on unused inputs."""
import argparse
import csv
from copy import deepcopy
from itertools import product
from pathlib import Path

from advance_preview_repair import checked_phase, long_pass
from study_preview_repair import MARGIN, ROOT, atomic_json, digest, input_payload, rank, read, sha, study
from study_preview_onset_reserve import (BASE, C20, OUT, PEAKS, candidate, designs, environment,
                                        evaluate, pool_cases, sources)


def dependencies():
    result = sources()
    for name in ('advance_preview_onset_reserve.py', 'audit_preview_reserve_repair.py',
                 'audit_preview_persistence.py', 'audit_preview_repair.py',
                 'audit_preview_tenth_second.py', 'audit_preview_convex.py',
                 'check_compensation_evidence.py', 'advance_preview_round3.py'):
        result[f'scripts/{name}'] = sha(ROOT/'scripts'/name)
    return result


def old_index():
    index = read(BASE.with_name('observed-input-index.json'))
    for stage in ('fresh', 'long', 'regression'):
        for key in read(C20/stage/'plan.json')['input_sha256']:
            index.setdefault(key, 'C20/'+stage)
    return index


def evidence_versions():
    return {f'{phase}/{name}':sha(OUT/phase/name) for phase in ('diagnosis','screen','regression')
            for name in ('plan.json','results.json','independent-raw-audit.json')} | {
                'shortlist.json':sha(OUT/'shortlist.json'), 'prefix-checks.json':sha(OUT/'prefix-checks.json')}


def pairing_check(r, old, old_folder):
    """Compare actual prefixes bytewise and check identity whenever the reserve is off."""
    assert r['input_sha256'] == old['input_sha256']
    path = OUT/r['trace_file']
    prior = old_folder/old['trace_file']
    assert sha(path) == r['trace_sha256'] and sha(prior) == old['trace_sha256']
    with path.open('rb') as a, prior.open('rb') as b:
        for _ in range(295):  # header, samples 0..293
            assert a.readline() == b.readline(), (path, prior)
    with path.with_name('observer.csv').open(encoding='utf-8',newline='') as f:
        active = next(row for row in csv.DictReader(f) if row['sample_index']=='294')['reserve_active']=='True'
    applied = active and r['controller']['sampling']['measurement_delay_s'] > 0
    same = old['trace_sha256'] == r['trace_sha256']
    if not applied:
        assert same, (path, prior)
    return applied, same


def check_selection():
    selection = read(OUT/'frozen/selection.json')
    assert selection['source_sha256'] == dependencies()
    study.assert_sources(selection['source_sha256'])
    assert selection['environment'] == environment()
    assert selection['development_sha256'] == evidence_versions()
    assert selection['factory_module'] == 'preview_onset_reserve_mpc'
    assert selection['factory_class'] == 'PreviewOnsetReserveMPC'
    assert selection['baseline_sha256'] == sha(BASE)
    path = OUT/'frozen/observed-input-index.json'
    assert selection['observed_index_sha256'] == sha(path) and read(path) == old_index()
    rows = read(OUT/'regression/results.json')
    cid = read(OUT/'shortlist.json')['eligible'][0]
    assert selection['chosen'] == candidate(cid) | rank(rows)[0]
    assert len(rows) == 1132 and all(r['candidate_id']==cid and r['passed']
                                    and r['parameters']==selection['chosen']['parameters'] for r in rows)
    return selection


def freeze():
    plans, results = {}, {}
    cases, first, second = designs()
    for stage, indices in [('diagnosis',first),('screen',second),('regression',range(len(cases)))]:
        plan, records = checked_phase(OUT, stage)
        assert plan['cases'] == [cases[i] for i in indices]
        assert plan['input_sha256'] == [digest(input_payload(cases[i]['config'])) for i in indices]
        assert plan['source_sha256'] == sources()
        assert all(r['parameters'] == candidate(r['candidate_id'])['parameters'] for r in records)
        assert all(r['controller']['type']=='PreviewOnsetReserveMPC' for r in records)
        plans[stage], results[stage] = plan, records
    diagnosis, screen, full = (results[s] for s in ('diagnosis','screen','regression'))
    assert {r['candidate_id'] for r in diagnosis} == set(PEAKS)
    ids = {s['candidate_id'] for s in rank(diagnosis) if s['passes']==s['cases']}
    assert ids == {r['candidate_id'] for r in screen}
    combined = rank([r for r in diagnosis if r['candidate_id'] in ids]+screen)
    qualified = [s['candidate_id'] for s in combined if s['passes']==s['cases']]
    assert read(OUT/'shortlist.json') == dict(combined=combined,eligible=qualified)
    cid = qualified[0]
    assert len(full)==1132 and all(r['candidate_id']==cid and r['passed'] for r in full)
    assert plans['regression']['shortlist_sha256']==sha(OUT/'shortlist.json')
    short = {r['input_sha256']:r for r in diagnosis+screen if r['candidate_id']==cid}
    assert len(short)==len(first)+len(second)
    base = {r['input_sha256']:r for r, _ in pool_cases()}
    assert set(base)=={r['input_sha256'] for r in full}
    pairs = []
    for r in full:
        h = r['input_sha256']
        if h in short:
            assert short[h]['trace_sha256']==r['trace_sha256']
        active,same = pairing_check(r,base[h],C20)
        pairs.append(dict(index=r['case_index'],reserve_applied=active,identical=same,
                          input_sha256=h,baseline=base[h]['trace_file'],candidate=r['trace_file']))
    atomic_json(OUT/'prefix-checks.json',dict(pairs=pairs,checked_pre_decision_samples=294,
                identical=sum(p['identical'] for p in pairs),reserve_applied=sum(p['reserve_applied'] for p in pairs)))
    folder=OUT/'frozen'
    folder.mkdir()
    version=dependencies()
    for name,h in version.items():
        if name.startswith('outputs/'):
            continue
        dest=folder/'source'/name
        dest.parent.mkdir(exist_ok=True,parents=True)
        dest.write_bytes((ROOT/name).read_bytes())
        assert sha(dest)==h
    atomic_json(folder/'observed-input-index.json',old_index())
    atomic_json(folder/'selection.json',dict(created=study.now(),chosen=candidate(cid)|rank(full)[0],
        factory_module='preview_onset_reserve_mpc',factory_class='PreviewOnsetReserveMPC',
        source_sha256=version,environment=environment(),development_sha256=evidence_versions(),
        baseline_sha256=sha(BASE),observed_index_sha256=sha(folder/'observed-input-index.json'),
        exact_screen_replays=len(short),fresh_inputs_not_yet_generated=True,
        true_mass_access=False,disturbance_preview=False,reference_only_preview=True))
    print('Frozen', check_selection()['chosen'],sha(folder/'selection.json'),flush=True)


def fresh_design():
    short=[]
    for b in range(4):
        short.extend(study.space_filling(32,293101+b,294001+32*b))
    short.extend(study.corners(293991))
    short.extend(dict(family='no_load',config=study.case(m,d,0.,1.2,.6,294201+i))
                 for i,(m,d) in enumerate(product((.5,1.15,1.8),(0.,.02,.06,.1))))
    for seed in range(291101,291109):
        for item in read(MARGIN/'plan.json')['cases'][:12]:
            c=deepcopy(item['config'])
            c['conditions']['seed']=seed
            short.append(dict(family='noise_retest_'+item['family'],config=c))
    short.extend(dict(family='nearby',config=study.case(m,.1,-2.,s,w,seed))
                 for seed,m,s,w in product((291201,291202),(.5,1.8),(7.2,7.5,7.7),(.6,2.4)))
    long=[dict(family='long_pulse',config=study.case(m,d,a,7.8,2.4,295001+i,120.))
          for i,(m,d,a) in enumerate(product((.5,1.8),(0.,.1),(-2.,2.)))]
    long.extend(dict(family='long_no_load',config=study.case(m,d,0.,1.2,.6,295101+i,120.))
                for i,(m,d) in enumerate(product((.5,1.8),(0.,.1))))
    assert len(short)==292 and len(long)==12
    hashes=[digest(input_payload(item['config'])) for item in short+long]
    assert len(set(hashes))==304 and not set(hashes).intersection(old_index())
    return dict(fresh=short,long=long)


def launch(phase, workers):
    snapshot=check_selection()
    cid=snapshot['chosen']['candidate_id']
    cases=fresh_design()[phase]
    evaluate(phase,cases,[cid,20] if phase=='fresh' else [cid],workers,snapshot['source_sha256'],
             frozen_selection_sha256=sha(OUT/'frozen/selection.json'),distinct_from_observed=True,
             observed_input_count=len(old_index()))


def receipt():
    snapshot=check_selection()
    cid=snapshot['chosen']['candidate_id']
    fingerprint=sha(OUT/'frozen/selection.json')
    phases={}
    for phase,expected in fresh_design().items():
        plan,rows=checked_phase(OUT,phase)
        assert plan['frozen_selection_sha256']==fingerprint
        assert plan['source_sha256']==snapshot['source_sha256'] and plan['cases']==expected
        assert plan['input_sha256']==[digest(input_payload(c['config'])) for c in expected]
        assert {r['candidate_id'] for r in rows}==({20,cid} if phase=='fresh' else {cid})
        assert all(r['parameters']==candidate(r['candidate_id'])['parameters'] for r in rows)
        assert all(r['controller']['type']==('PreviewPersistenceMPC' if r['candidate_id']==20
                                              else snapshot['factory_class']) for r in rows)
        phases[phase]=rows
    short=phases['fresh']
    new=[r for r in short if r['candidate_id']==cid]
    old={r['input_sha256']:r for r in short if r['candidate_id']==20}
    paired=[(r,old[r['input_sha256']]) for r in new]
    assert len(new)==len(old)==292
    checks=[pairing_check(r,b,OUT) for r,b in paired]
    long=phases['long']
    passed=all(r['passed'] for r in new) and all(map(long_pass,long))
    summary=dict(finite_study_passed=passed,frozen_selection_sha256=fingerprint,paired=rank(short),
        ordinary=rank([r for r in short if r['case_index']<172]),
        noise_retest=rank([r for r in short if 172<=r['case_index']<268]),
        nearby=rank([r for r in short if r['case_index']>=268]),
        reserve_applied=sum(a for a,s in checks),identical=sum(s for a,s in checks),
        improved=sum(r['nrmse']<b['nrmse'] for r,b in paired),
        regressed=sum(r['nrmse']>b['nrmse'] for r,b in paired),
        new_failures=[r['trace_file'] for r in new if not r['passed']],
        baseline_failures=[r['trace_file'] for r in old.values() if not r['passed']],
        long_failures=[r['trace_file'] for r in long if not long_pass(r)],
        long_recovery_passes=sum(map(long_pass,long)),worst_tail_error=max(r['tail_max_error'] for r in long),
        audit_sha256={p:sha(OUT/p/'independent-raw-audit.json') for p in phases})
    path=OUT/'frozen/validation-receipt.json'
    if path.exists():
        assert read(path)==summary
    else:
        atomic_json(path,summary)
    print(summary,flush=True)


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Run with integrity checks enabled')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase',choices=['freeze','fresh','long','receipt'])
    parser.add_argument('--workers',type=int,default=16)
    args=parser.parse_args()
    if args.phase=='freeze':
        freeze()
    elif args.phase=='receipt':
        receipt()
    else:
        launch(args.phase,args.workers)
