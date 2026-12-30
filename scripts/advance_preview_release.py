"""Verify, freeze, and only then generate paired input blocks for repair 06."""
import argparse
from copy import deepcopy
from itertools import product
from pathlib import Path
import statistics

from advance_preview_repair import checked_phase, long_pass
from study_preview_repair import MARGIN, ROOT, atomic_json, digest, input_payload, rank, read, sha, study
from study_preview_release import (BASE, OLD, OUT, FACTORY, OPTIONS, branch, candidate, design, environment,
                                  evaluate, factory, passing, pool, sources)

FROZEN = OUT/'frozen'
FILE = FROZEN/'selection.json'
DEV = ('diagnosis','screen','regression')


def save(path, data):
    if path.exists():
        assert read(path)==data
    else:
        atomic_json(path,data)


def dependencies():
    files = [Path(__file__),ROOT/'scripts/audit_preview_release.py',ROOT/'scripts/audit_preview_release_reuse.py',
             ROOT/'scripts/run_preview_010.py',MARGIN/'plan.json']
    return sources() | {p.relative_to(ROOT).as_posix():sha(p) for p in files}


def old_index():
    index = read(BASE.with_name('observed-input-index.json'))
    assert len(index)==4324
    for phase in ('fresh','long','regression'):
        for key in read(OLD/phase/'plan.json')['input_sha256']:
            index.setdefault(key,'C22/'+phase)
    assert len(index)==4628
    return index


def versions():
    files = [OUT/phase/name for phase in DEV for name in ('plan.json','results.json','independent-raw-audit.json')]
    files += [OUT/name for name in ('shortlist.json','regression-reuse.json','development-pairs.json')]
    return {p.relative_to(OUT).as_posix():sha(p) for p in files}


def verify(phase,expected,ids):
    plan,rows = checked_phase(OUT,phase)
    audit = read(OUT/phase/'independent-raw-audit.json')
    assert audit['python']=='3.9.13' and 'audit_preview_release.py' in audit['audit_sha256']
    assert plan['cases']==expected and plan['candidates']==[candidate(i) for i in ids]
    assert plan['input_sha256']==[digest(input_payload(c['config'])) for c in expected]
    assert len(rows)==len(ids)*len(expected)
    assert {(r['case_index'],r['candidate_id']) for r in rows}==set(product(range(len(expected)),ids))
    for r in rows:
        cid = r['candidate_id']
        assert r['parameters']==candidate(cid)['parameters'] and r['controller']['type']==factory(cid)[1]
        assert r['input_sha256']==plan['input_sha256'][r['case_index']]
    if phase in DEV:
        assert plan['source_sha256']==sources() and set(plan['input_sha256'])<=old_index().keys()
    else:
        assert plan['source_sha256']==dependencies() and plan['frozen_selection_sha256']==sha(FILE)
        assert plan['observed_input_count']==4628 and plan['distinct_from_observed']
    return rows


def summary(rows):
    worst = max(rows,key=lambda r:r['nrmse'])
    return dict(cases=len(rows),passes=sum(r['passed'] for r in rows),
                worst_nrmse=worst['nrmse'],worst_input_sha256=worst['input_sha256'],
                mean_nrmse=statistics.mean(r['nrmse'] for r in rows),
                worst_variation=max(r['input_variation_rate'] for r in rows),
                max_clip=max(r['metrics']['saturation_fraction'] for r in rows),
                max_occupancy=max(r['bound_occupancy'] for r in rows),
                max_residual=max(r['maximum_projected_gradient'] for r in rows),
                unsuccessful_steps=sum(r['solver_unsuccessful_steps'] for r in rows))


def combine(stage,origin,old,base,actual):
    reuse = read(OUT/(stage+'-reuse.json'))
    assert reuse['passed'] and reuse['script_sha256']==sha(ROOT/'scripts/audit_preview_release_reuse.py')
    for path,value in reuse['origin_audits'].items():
        assert sha(ROOT/path/'independent-raw-audit.json')==value
    by_key = {r['input_sha256']:r for r in actual}
    reused = {r['input_sha256']:r for r in reuse['entries']}
    assert not reused.keys() & by_key.keys()
    assert set(reused)|set(by_key)=={r['input_sha256'] for r in old}
    assert len(actual)==len(by_key)==reuse['rerun']
    assert len(reused)==reuse['reused'] and len(base)==len(old)==reuse['total']
    pairs,full = [],[]
    for i,(b,(root,a)) in enumerate(zip(old,base)):
        h = b['input_sha256']
        assert a['input_sha256']==h
        prior = origin/b['trace_file']
        original = root/a['trace_file']
        assert sha(original)==a['trace_sha256'] and sha(prior)==b['trace_sha256']
        if h in by_key:
            c = by_key[h]
            location = OUT/c['trace_file']
            with prior.open('rb') as x,location.open('rb') as y:
                for _ in range(295):
                    assert x.readline()==y.readline()
            if not branch(b):
                assert c['trace_sha256']==b['trace_sha256']
        else:
            assert not branch(b) and reused[h]['trace_sha256']==b['trace_sha256']
            assert reused[h]['passed']==b['passed']
            c,location = b,prior
        full.append(c)
        pairs.append(dict(index=i,input_sha256=h,reused=h in reused,
                          traces=[p.relative_to(ROOT).as_posix() for p in (original,prior,location)],
                          nrmse=[r['nrmse'] for r in (a,b,c)],variation=[r['input_variation_rate'] for r in (a,b,c)],
                          passed=[r['passed'] for r in (a,b,c)]))
    return full,pairs


def freeze():
    assert not FROZEN.exists()
    cases,old,base = pool()
    indices = design()
    def check(phase,ids):
        plan = read(OUT/phase/'plan.json')
        assert plan['original_indices']==indices[phase]
        return verify(phase,[cases[i] for i in indices[phase]],ids)
    first = check('diagnosis',list(OPTIONS))
    ids = sorted(passing(first))
    second = check('screen',ids)
    combined = [r for r in first if r['candidate_id'] in ids]+second
    assert read(OUT/'shortlist.json')==dict(combined=rank(combined),eligible=passing(combined))
    cid = passing(combined)[0]
    assert read(OUT/'regression/plan.json')['shortlist_sha256']==sha(OUT/'shortlist.json')
    actual = check('regression',[cid])
    short = {r['input_sha256']:r['trace_sha256'] for r in combined if r['candidate_id']==cid}
    assert short.items()<={r['input_sha256']:r['trace_sha256'] for r in actual}.items()
    full,pairs = combine('regression',OLD,old,base,actual)
    assert len(full)==1424 and all(r['passed'] for r in full)
    save(OUT/'development-pairs.json',pairs)
    version = dependencies()
    study.assert_sources(version)
    FROZEN.mkdir()
    for name,value in version.items():
        if name.startswith('outputs/'):
            continue
        dest = FROZEN/'source'/name
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes((ROOT/name).read_bytes())
        assert sha(dest)==value
    save(FROZEN/'observed-input-index.json',old_index())
    save(FILE,dict(created=study.now(),chosen=candidate(cid)|summary(full),factory_module=FACTORY[0],
                   factory_class=FACTORY[1],environment=environment(),source_sha256=version,
                   development_sha256=versions(),fresh_inputs_not_yet_generated=True,
                   observed_index_sha256=sha(FROZEN/'observed-input-index.json'),observed_count=4628,
                   independent_reruns=len(actual),identity_reuse=len(full)-len(actual),
                   exact_screen_replays=len(short),baseline_sha256=sha(BASE),true_mass_access=False,
                   disturbance_preview=False,reference_only_preview=True))
    print('Frozen',checked()['chosen'],sha(FILE),flush=True)


def checked():
    snap = read(FILE)
    assert snap['source_sha256']==dependencies() and snap['development_sha256']==versions()
    study.assert_sources(snap['source_sha256'])
    for name,value in snap['source_sha256'].items():
        if not name.startswith('outputs/'):
            assert sha(FROZEN/'source'/name)==value
    assert snap['environment']==environment() and snap['baseline_sha256']==sha(BASE)
    assert snap['observed_index_sha256']==sha(FROZEN/'observed-input-index.json')
    assert read(FROZEN/'observed-input-index.json')==old_index()
    cid = read(OUT/'shortlist.json')['eligible'][0]
    assert snap['chosen']['passes']==snap['chosen']['cases']==1424
    assert candidate(cid).items()<=snap['chosen'].items()
    assert (snap['factory_module'],snap['factory_class'])==FACTORY
    return snap


def fresh_design():
    checked()
    short = []
    for b in range(4):
        short.extend(study.space_filling(32,303101+b,304001+32*b))
    short.extend(study.corners(303991))
    short.extend(dict(family='no_load',config=study.case(m,d,0.,1.2,.6,304201+i))
                 for i,(m,d) in enumerate(product((.5,1.15,1.8),(0.,.02,.06,.1))))
    for seed in range(301101,301109):
        for item in read(MARGIN/'plan.json')['cases'][:12]:
            c = deepcopy(item['config'])
            c['conditions']['seed'] = seed
            short.append(dict(family='noise_retest_'+item['family'],config=c))
    short.extend(dict(family='nearby',config=study.case(m,.1,-2.,s,w,seed))
                 for seed,m,s,w in product((301201,301202),(.5,1.8),(7.2,7.5,7.7),(.6,2.4)))
    long = [dict(family='long_pulse',config=study.case(m,d,a,7.8,2.4,305001+i,120.))
            for i,(m,d,a) in enumerate(product((.5,1.8),(0.,.1),(-2.,2.)))]
    long.extend(dict(family='long_no_load',config=study.case(m,d,0.,1.2,.6,305101+i,120.))
                for i,(m,d) in enumerate(product((.5,1.8),(0.,.1))))
    hashes = [digest(input_payload(c['config'])) for c in short+long]
    assert len(short)==292 and len(long)==12
    assert len(set(hashes))==304 and not set(hashes)&old_index().keys()
    return short,long


def ordered(rows,cid):
    return sorted((r for r in rows if r['candidate_id']==cid),key=lambda r:r['case_index'])


def launch(phase,workers):
    snap = checked()
    short,long = fresh_design()
    ids = [snap['chosen']['candidate_id']]
    extra = {}
    if phase=='fresh':
        batch,ids = short,[20,22]
    elif phase=='challenge':
        old = ordered(read(OUT/'fresh/results.json'),22)
        assert len(old)==292
        indices = [i for i,r in enumerate(old) if branch(r)]
        batch = [short[i] for i in indices]
        extra.update(original_indices=indices,baseline_results_sha256=sha(OUT/'fresh/results.json'))
    else:
        assert phase=='long'
        batch = long
    evaluate(phase,batch,ids,workers,snap['source_sha256'],frozen_selection_sha256=sha(FILE),
             distinct_from_observed=True,observed_input_count=4628,**extra)


def receipt():
    snap = checked()
    cid = snap['chosen']['candidate_id']
    short,long = fresh_design()
    records = verify('fresh',short,[20,22])
    old,base = ordered(records,22),ordered(records,20)
    indices = [i for i,r in enumerate(old) if branch(r)]
    plan = read(OUT/'challenge/plan.json')
    assert plan['original_indices']==indices and plan['baseline_results_sha256']==sha(OUT/'fresh/results.json')
    actual = verify('challenge',[short[i] for i in indices],[cid])
    recovery = verify('long',long,[cid])
    full,pairs = combine('fresh',OUT,old,[(OUT,r) for r in base],actual)
    save(OUT/'fresh-pairs.json',pairs)
    cohorts = {'C20':base,'C22':old,'C'+str(cid):full}
    groups = {name:{label:summary(rows[start:end]) for label,rows in cohorts.items()}
              for name,start,end in [('ordinary',0,172),('noise_retest',172,268),('nearby',268,292),('all',0,292)]}
    failures = {label:[i for i,r in enumerate(rows) if not r['passed']] for label,rows in cohorts.items()}
    result = dict(frozen_selection_sha256=sha(FILE),groups=groups,failed_indices=failures,
                  finite_study_passed=all(r['passed'] for r in full) and all(map(long_pass,recovery)),
                  independent_reruns=len(actual),identity_reuse=len(full)-len(actual),unseen_input_count=304,
                  distinct_from_observed_count=4628,paired_sha256=sha(OUT/'fresh-pairs.json'),
                  reuse_sha256=sha(OUT/'fresh-reuse.json'),
                  improved=sum(c['nrmse']<b['nrmse'] for b,c in zip(old,full)),
                  regressed=sum(c['nrmse']>b['nrmse'] for b,c in zip(old,full)),
                  long_recovery_passes=sum(map(long_pass,recovery)),
                  long_failures=[r['trace_file'] for r in recovery if not long_pass(r)],
                  worst_tail_error=max(r['tail_max_error'] for r in recovery),
                  long_constraints=summary(recovery),
                  audit_sha256={p:sha(OUT/p/'independent-raw-audit.json') for p in ('fresh','challenge','long')})
    target = FROZEN/'validation-receipt.json'
    save(target,result)
    save(FROZEN/'research-replay-only.json',dict(require_frozen_environment=True,
         controller=dict(module=FACTORY[0],factory=FACTORY[1],parameters=snap['chosen']['parameters']),
         evidence=dict(frozen_selection_file=FILE.relative_to(ROOT).as_posix(),
                       frozen_selection_sha256=sha(FILE),validation_receipt_sha256=sha(target)),
         default_experiment=pool()[0][1412]['config']))
    print(groups['all'],failures,result['finite_study_passed'])


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase',choices=['freeze','fresh','challenge','long','receipt'])
    parser.add_argument('--workers',type=int,default=16)
    args = parser.parse_args()
    if args.phase=='freeze':
        freeze()
    elif args.phase=='receipt':
        receipt()
    else:
        launch(args.phase,args.workers)
