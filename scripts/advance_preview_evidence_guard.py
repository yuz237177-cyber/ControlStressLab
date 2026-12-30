"""Verify, freeze, and only then generate paired input blocks for repair 08."""
import argparse
from copy import deepcopy
from itertools import product
from pathlib import Path
import statistics

from advance_preview_repair import checked_phase, long_pass
from study_preview_repair import MARGIN, ROOT, atomic_json, digest, input_payload, rank, read, sha, study
from study_preview_evidence_guard import (BASE, OLD, OUT, FACTORY, ARMS, DIAG, branch, candidate, design, environment,
                                  evaluate, factory, qualified, block, choose, reruns, pool, sources)

FROZEN = OUT/'frozen'
FILE = FROZEN/'selection.json'
DEV = ('diagnosis','screenL','screenH','regression')


def save(path, data):
    if path.exists():
        assert read(path)==data
    else:
        atomic_json(path,data)


def dependencies():
    files = [Path(__file__),ROOT/'scripts/audit_preview_evidence_guard.py',ROOT/'scripts/audit_preview_guard_reuse.py',
             ROOT/'scripts/test_preview_evidence_guard.py',
             ROOT/'scripts/run_preview_010.py',MARGIN/'plan.json']
    return sources() | {p.relative_to(ROOT).as_posix():sha(p) for p in files}


def old_index():
    index = read(OLD/'observed-after-validation.json')
    observed = set(read(BASE.with_name('observed-input-index.json')))
    assert len(observed)==4932
    for phase in ('fresh','long'):
        observed.update(read(OLD/phase/'plan.json')['input_sha256'])
    assert len(index)==5268 and set(index)==observed
    return index


def versions():
    files = [OUT/phase/name for phase in DEV for name in ('plan.json','results.json','independent-raw-audit.json')]
    files += [OUT/name for name in ('shortlist.json','regression-reuse.json','development-pairs.json')]
    return {p.relative_to(OUT).as_posix():sha(p) for p in files}


def verify(phase,expected,ids):
    plan,rows = checked_phase(OUT,phase)
    audit = read(OUT/phase/'independent-raw-audit.json')
    assert audit['python']=='3.9.13' and 'audit_preview_evidence_guard.py' in audit['audit_sha256']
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
        assert plan['observed_input_count']==5268 and plan['distinct_from_observed']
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


def combine(stage,actual):
    proof = read(OUT/(stage+'-reuse.json'))
    assert proof['passed'] and proof['python']=='3.9.13'
    assert proof['script_sha256']==sha(ROOT/'scripts/audit_preview_guard_reuse.py')
    for path,value in proof['origin_audits'].items():
        assert sha(ROOT/path/'independent-raw-audit.json')==value
    if stage=='regression':
        keys = [p['input_sha256'] for p in pool()[1]]
    else:
        keys = read(OUT/'fresh/plan.json')['input_sha256']
    assert [e['input_sha256'] for e in proof['entries']]==keys
    runs = {r['input_sha256']:r for r in actual}
    assert len(actual)==len(runs)==proof['rerun']
    assert len(keys)==proof['total']==proof['rerun']+proof['reused']
    pairs,base,full = [],[],[]
    for i,e in enumerate(proof['entries']):
        h = e['input_sha256']
        path = ROOT/e['source']
        b = read(path.with_name('result.json'))
        assert b['input_sha256']==h and b['trace_sha256']==sha(path)==e['trace_sha256']
        assert b['passed']==e['passed'] and abs(e['nrmse']-b['nrmse'])<1e-11
        assert branch(b)==e['eligible']
        if h in runs:
            c = runs[h]
            assert e['rerun']==c['trace_file']
            location = OUT/c['trace_file']
        else:
            assert not e['rerun'] and e['anchor'] is None
            c,location = b,path
        base.append(b)
        full.append(c)
        pairs.append(dict(index=i,input_sha256=h,reused=h not in runs,
                          traces=[p.relative_to(ROOT).as_posix() for p in (path,location)],
                          nrmse=[r['nrmse'] for r in (b,c)],variation=[r['input_variation_rate'] for r in (b,c)],
                          passed=[r['passed'] for r in (b,c)]))
    return base,full,pairs


def freeze():
    assert not FROZEN.exists()
    cases,old,_ = pool()
    indices=design()
    indices['regression']=reruns(indices)
    def check(phase,ids):
        plan=read(OUT/phase/'plan.json')
        assert plan['original_indices']==indices[phase]
        return verify(phase,[cases[i] for i in indices[phase]],ids)
    first=check('diagnosis',ARMS)
    screen={g:check('screen'+g,qualified(block(first,g))[:3]) for g in DIAG}
    data=choose(first,screen)
    assert data==read(OUT/'shortlist.json')
    cid=data['winner']
    assert cid is not None
    assert sha(OUT/'shortlist.json')==read(OUT/'regression/plan.json')['shortlist_sha256']
    actual=check('regression',[cid])
    replay={r['input_sha256']:OUT/r['trace_file'] for r in actual}
    short={}
    for g in DIAG:
        win=data[g]['eligible'][0]
        for row in block(first,g)+screen[g]:
            if row['candidate_id']==win:
                key=row['input_sha256']
                origin=OUT/row['trace_file']
                assert sha(origin)==sha(replay[key])
                assert sha(origin.with_name('observer.csv'))==sha(replay[key].with_name('observer.csv'))
                short[key]=row['trace_sha256']
    assert len(short)==sum(len(indices[s]) for s in DEV[:-1])
    base,full,pairs = combine('regression',actual)
    save(OUT/'development-pairs.json',pairs)
    assert len(full)==2040 and all(r['passed'] for r in full)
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
    save(FILE,dict(created=study.now(),chosen=candidate(cid)|summary(full),baseline=summary(base),factory_module=FACTORY[0],
                   factory_class=FACTORY[1],environment=environment(),source_sha256=version,
                   development_sha256=versions(),fresh_inputs_not_yet_generated=True,
                   observed_index_sha256=sha(FROZEN/'observed-input-index.json'),observed_count=5268,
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
    cid = read(OUT/'shortlist.json')['winner']
    assert snap['chosen']['passes']==snap['chosen']['cases']==2040
    assert candidate(cid).items()<=snap['chosen'].items()
    assert (snap['factory_module'],snap['factory_class'])==FACTORY
    return snap


def fresh_design():
    checked()
    short = []
    for b in range(4):
        short.extend(study.space_filling(32,323101+b,324001+32*b))
    short.extend(study.corners(323991))
    short.extend(dict(family='no_load',config=study.case(m,d,0.,1.2,.6,324201+i))
                 for i,(m,d) in enumerate(product((.5,1.15,1.8),(0.,.02,.06,.1))))
    for seed in range(321101,321109):
        for item in read(MARGIN/'plan.json')['cases'][:12]:
            c = deepcopy(item['config'])
            c['conditions']['seed'] = seed
            short.append(dict(family='noise_retest_'+item['family'],config=c))
    short.extend(dict(family='nearby',config=study.case(m,.1,-2.,s,w,seed))
                 for seed,m,s,w in product((321201,321202),(.5,1.8),(7.2,7.5,7.7),(.6,2.4)))
    short.extend(dict(family='width_stress',config=study.case(.5,.1,-2.,s,w,seed))
                 for seed,s,w in product((321301,321302),(2.4,4.8,6.6,7.2),(.6,.62,.70,2.4)))
    short.extend(dict(family='heavy_stress',config=study.case(1.8,.1,a,t,w,seed))
                 for seed,t,w,a in product((321401,321402),(6.6,7.2,7.5,7.8),(.6,2.4),(-2.,2.)))
    long = [dict(family='long_pulse',config=study.case(m,d,a,7.8,2.4,325001+i,120.))
            for i,(m,d,a) in enumerate(product((.5,1.8),(0.,.1),(-2.,2.)))]
    long.extend(dict(family='long_no_load',config=study.case(m,d,0.,1.2,.6,325101+i,120.))
                for i,(m,d) in enumerate(product((.5,1.8),(0.,.1))))
    hashes = [digest(input_payload(c['config'])) for c in short+long]
    assert len(short)==356 and len(long)==12
    assert len(set(hashes))==368 and not set(hashes)&old_index().keys()
    return short,long


def ordered(rows,cid):
    return sorted((r for r in rows if r['candidate_id']==cid),key=lambda r:r['case_index'])


def launch(phase,workers):
    snap = checked()
    short,long = fresh_design()
    ids = [snap['chosen']['candidate_id']]
    extra = {}
    if phase=='fresh':
        batch,ids = short,[34]
    elif phase=='challenge':
        old = ordered(read(OUT/'fresh/results.json'),34)
        assert len(old)==356
        indices = [i for i,r in enumerate(old) if branch(r)]
        batch = [short[i] for i in indices]
        extra.update(original_indices=indices,baseline_results_sha256=sha(OUT/'fresh/results.json'))
    else:
        assert phase=='long'
        batch = long
    evaluate(phase,batch,ids,workers,snap['source_sha256'],frozen_selection_sha256=sha(FILE),
             distinct_from_observed=True,observed_input_count=5268,**extra)


def receipt():
    snap = checked()
    cid = snap['chosen']['candidate_id']
    short,long = fresh_design()
    records = verify('fresh',short,[34])
    old = ordered(records,34)
    indices = [i for i,r in enumerate(old) if branch(r)]
    plan = read(OUT/'challenge/plan.json')
    assert plan['original_indices']==indices and plan['baseline_results_sha256']==sha(OUT/'fresh/results.json')
    actual = verify('challenge',[short[i] for i in indices],[cid])
    recovery = verify('long',long,[cid])
    base,full,pairs = combine('fresh',actual)
    assert base==old
    save(OUT/'fresh-pairs.json',pairs)
    cohorts = {'C34':old,'C'+str(cid):full}
    groups = {name:{label:summary(rows[start:end]) for label,rows in cohorts.items()}
              for name,start,end in [('ordinary',0,172),('noise_retest',172,268),('nearby',268,292),
                                      ('original',0,292),('stress',292,324),('previous_structure',0,324),('heavy_stress',324,356),('all',0,356)]}
    failures = {label:[i for i,r in enumerate(rows) if not r['passed']] for label,rows in cohorts.items()}
    result = dict(frozen_selection_sha256=sha(FILE),groups=groups,failed_indices=failures,
                  finite_study_passed=all(r['passed'] for r in full) and all(map(long_pass,recovery)),
                  independent_reruns=len(actual),identity_reuse=len(full)-len(actual),unseen_input_count=368,
                  distinct_from_observed_count=5268,paired_sha256=sha(OUT/'fresh-pairs.json'),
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
         default_experiment=pool()[0][1991]['config']))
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
