"""Paired width-prior study. Registration, cohort and ranking are immutable."""
import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path
import random
from statistics import fmean

from study_preview_release import OUT as OLD, OLD as FIFTH, branch, environment
from study_preview_repair import ROOT, study, atomic_json, digest, input_payload, read, sha, init_worker, rank, worker

OUT = ROOT/'outputs/preview-repair-07'
BASE = OLD/'frozen/selection.json'
PROTOCOL = ROOT/'docs/PREVIEW_REPAIR_07_PROTOCOL.md'
OPTIONS = {32+4*j+i:(q,a) for j,q in enumerate((2,1)) for i,a in enumerate((1.,0.,-2.,-5.))}
DIAG = [1424+i for i in (268,269,172,173,198,199)]+[1412,1413,658,746]
FACTORY = ('preview_width_window_mpc','PreviewWidthWindowMPC')


def sources():
    original = read(BASE)
    assert sha(BASE) == read(BASE.with_name('validation-receipt.json'))['frozen_selection_sha256']
    assert sha(BASE) == '6a22b0ec22bf2cd2af22f45ca4da34a1c052bce09b1a333b7eea9de0153f0084'
    assert environment() == original['environment']
    files = [Path(__file__), ROOT/'scripts/preview_width_window_mpc.py', PROTOCOL, BASE,
             BASE.with_name('validation-receipt.json'),BASE.with_name('observed-input-index.json')]
    files += [OLD/f for f in ('development-pairs.json','fresh-pairs.json','delivery-checks.json',
                               'observed-after-validation.json','regression-reuse.json','fresh-reuse.json')]
    for stage in ('regression','fresh','challenge','long'):
        files.extend(OLD/stage/f for f in ('plan.json','results.json','independent-raw-audit.json'))
    return original['source_sha256'] | {p.relative_to(ROOT).as_posix():sha(p) for p in files}


def candidate(cid):
    params = read(BASE)['chosen']['parameters'].copy()
    if cid!=29:
        q,a = OPTIONS[cid]
        params.update(lead_delays=q,window_log_odds=a)
    return dict(candidate_id=cid,parameters=params)


def factory(cid):
    return ('preview_release_mpc','PreviewReleaseMPC') if cid==29 else FACTORY


@lru_cache(None)
def pool():
    pairs = read(OLD/'development-pairs.json')+read(OLD/'fresh-pairs.json')
    cases,keys = [],[]
    for root,phase in ((FIFTH,'regression'),(FIFTH,'fresh'),(OLD,'fresh')):
        plan = read(root/phase/'plan.json')
        cases.extend(plan['cases'])
        keys.extend(plan['input_sha256'])
    assert keys==[p['input_sha256'] for p in pairs] and len(set(keys))==len(keys)==1716
    return cases,pairs


def trigger(trace):
    n = 0
    with trace.with_name('observer.csv').open(encoding='utf-8-sig',newline='') as f:
        for r in csv.DictReader(f):
            n = n+1 if float(r['estimated_disturbance'])<=-1.25 else 0
            if n==10:
                return True
    return False


def design():
    cases,pairs = pool()
    subset,changed = [],[]
    for i,p in enumerate(pairs):
        path = ROOT/p['traces'][2]
        if 'preview-c29-' in path.name or 'preview-c29-' in path.parent.name:
            r = read(path.with_name('result.json'))
            assert r['candidate_id']==29 and r['input_sha256']==p['input_sha256']
            if branch(r):
                subset.append(i)
                if trigger(path):
                    changed.append(i)
    assert (len(subset),len(changed))==(334,190), (len(subset),len(changed))
    worst = lambda seq: sorted(set(seq)-set(DIAG),key=lambda i:(-pairs[i]['nrmse'][2],i))
    amp = lambda i: cases[i]['config']['disturbance']['amplitude']
    short = lambda i: cases[i]['config']['disturbance']['pulse_width_s']<=.8
    branch_cases = worst(subset)
    screen = [i for s in (True,False) for i in [k for k in branch_cases if amp(k)<0 and short(k)==s][:6]]
    screen += [i for i in branch_cases if amp(i)>0][:2]+[i for i in branch_cases if amp(i)==0][:2]
    screen += [i for i in branch_cases if cases[i]['family']=='interior'][:2]
    screen += sorted(branch_cases,key=lambda i:(-pairs[i]['variation'][2],i))[:2]
    heavy = worst(i for i,c in enumerate(cases) if c['config']['plant']['mass_kg']==1.8 and amp(i)<0)
    screen += [next(i for i in heavy if short(i)==s) for s in (True,False)]
    return dict(diagnosis=DIAG,screen=list(dict.fromkeys(screen)),regression=sorted(set(changed+DIAG+screen)))


def evaluate(stage, cases, ids, workers, version, **metadata):
    study.assert_sources(version)
    hashes = [digest(input_payload(c['config'])) for c in cases]
    assert cases and ids and len(hashes)==len(set(hashes)) and len(set(ids))==len(ids)
    folder = OUT/stage
    candidates = [candidate(cid) for cid in ids]
    jobs = study.jobs_for(folder, cases, [('preview', c['candidate_id'], c['parameters']) for c in candidates])
    random.Random(310111).shuffle(jobs)
    for job in jobs:
        job['factory_module'],job['factory_class'] = factory(job['candidate_id'])
    plan = dict(cases=cases, expected_runs=len(jobs), input_sha256=hashes, candidates=candidates,
                source_sha256=version, environment=environment(),
                order=[Path(j['folder']).name for j in jobs], **metadata)
    if not folder.exists():
        folder.mkdir()
        atomic_json(folder/'plan.json',dict(created=study.now(),**plan))
    else:
        saved = read(folder/'plan.json')
        saved.pop('created')
        assert saved==plan
    finished = {}
    pending = []
    for job in jobs:
        path = Path(job['folder'])
        if not path.exists():
            pending.append(job)
        else:
            row = read(path/'result.json')
            assert row['trace_sha256']==sha(path/'trace.csv')
            finished[path.name] = row
    if pending:
        with ProcessPoolExecutor(max_workers=min(workers,len(pending)),initializer=init_worker,initargs=(OUT,)) as executor:
            for job,row in zip(pending,executor.map(worker,pending)):
                finished[Path(job['folder']).name] = row
                if len(finished)%16==0 or len(finished)==len(jobs):
                    print(stage,len(finished),'/',len(jobs),flush=True)
    records = [finished[name] for name in plan['order']]
    for j,r in zip(jobs,records):
        assert (r['input_sha256'],r['candidate_id'],r['parameters'])==(hashes[j['case_index']],j['candidate_id'],j['parameters'])
    study.assert_sources(version)
    if (folder/'results.json').exists():
        assert read(folder/'results.json')==records
    else:
        atomic_json(folder/'results.json',records)
        atomic_json(folder/'summary.json',dict(candidates=rank(records),plan_sha256=sha(folder/'plan.json'),
                                               results_sha256=sha(folder/'results.json')))
    print(stage,rank(records),flush=True)
    return records


def selection(first,second):
    final = [r for r in first if r['candidate_id'] in finalists(first)]+second
    scores = rank(final)
    for s in scores:
        s['mean_nrmse'] = fmean(r['nrmse'] for r in final if r['candidate_id']==s['candidate_id'])
    scores.sort(key=lambda s:(s['cases']-s['passes'],s['worst_nrmse'],s['mean_nrmse'],
                              s['worst_variation'],s['candidate_id']))
    return dict(combined=scores,eligible=[s['candidate_id'] for s in scores if s['passes']==s['cases']])


def finalists(rows):
    return [s['candidate_id'] for s in rank(rows) if s['passes']==s['cases']][:3]


def develop(workers):
    version = sources()
    indices = design()
    cases,old = pool()
    OUT.mkdir(exist_ok=True)
    def run(stage,ids,**kwargs):
        numbers = indices[stage]
        batch = [cases[i] for i in numbers]
        assert [digest(input_payload(c['config'])) for c in batch]==[old[i]['input_sha256'] for i in numbers]
        return evaluate(stage,batch,ids,workers,version,original_indices=numbers,**kwargs)
    first = run('diagnosis',list(OPTIONS))
    ids = finalists(first)
    if not ids:
        return
    second = run('screen',ids)
    data = selection(first,second)
    path = OUT/'shortlist.json'
    if path.exists():
        assert read(path)==data
    else:
        atomic_json(path,data)
    if data['eligible']:
        run('regression',data['eligible'][:1],shortlist_sha256=sha(path))


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers',type=int,default=16)
    develop(parser.parse_args().workers)
