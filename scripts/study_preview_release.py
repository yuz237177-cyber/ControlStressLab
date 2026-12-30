"""Pre-registered, paired sixth repair. Retain original evidence and every trial."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path
import random

from study_preview_onset_reserve import (OUT as OLD, C20, environment, candidate as baseline)
from study_preview_repair import ROOT, study, atomic_json, digest, input_payload, read, sha, init_worker, rank, worker

OUT = ROOT/'outputs/preview-repair-06'
BASE = OLD/'frozen/selection.json'
PROTOCOL = ROOT/'docs/PREVIEW_REPAIR_06_PROTOCOL.md'
OPTIONS = {24:(True,False,0.), 25:(False,True,0.), 26:(True,True,0.),
           27:(False,False,.014), 28:(False,True,.014), 29:(False,True,.020),
           30:(True,True,.014), 31:(True,True,.020)}
FACTORY = ('preview_release_mpc', 'PreviewReleaseMPC')
DIAG = [1132+i for i in (280,281,270,271,234,172,139,201)] + [746,658,70,95]


def sources():
    original = read(BASE)
    assert sha(BASE) == read(BASE.with_name('validation-receipt.json'))['frozen_selection_sha256']
    assert sha(BASE) == '2538a051f8112ea57c54b135968406b229eb515ca6a7077de7e4a949cd6b49d2'
    assert environment() == original['environment']
    files = [Path(__file__), ROOT/'scripts/preview_release_mpc.py', PROTOCOL, BASE,
             BASE.with_name('validation-receipt.json'), BASE.with_name('observed-input-index.json')]
    for stage in ('regression','fresh','long'):
        files.extend(OLD/stage/f for f in ('plan.json','results.json','independent-raw-audit.json'))
    return original['source_sha256'] | {p.relative_to(ROOT).as_posix():sha(p) for p in files}


def candidate(cid):
    if cid in (20,22):
        return baseline(cid)
    a,b,w = OPTIONS[cid]
    return dict(candidate_id=cid, parameters=dict(baseline(22)['parameters'],
                early_response=a, cancel_reserve=b, plateau_m=w))


def factory(cid):
    return {20:('preview_persistence_mpc','PreviewPersistenceMPC'),
            22:('preview_onset_reserve_mpc','PreviewOnsetReserveMPC')}.get(cid,FACTORY)


@lru_cache(None)
def pool():
    cases, old, prior = [], [], {}
    for root in (C20,OLD):
        for stage in ('regression','fresh'):
            folder = root/stage
            audit = read(folder/'independent-raw-audit.json')
            assert audit['passed']
            for name in ('plan.json','results.json'):
                assert sha(folder/name)==audit['files_sha256'][stage+'/'+name]
            plan = read(folder/'plan.json')
            for r in sorted(read(folder/'results.json'),key=lambda r:r['case_index']):
                i = r['case_index']
                key = r['input_sha256']
                assert key == plan['input_sha256'][i]
                if r['candidate_id']==20:
                    assert key not in prior
                    prior[key] = (root,r)
                if root==OLD and r['candidate_id']==22:
                    cases.append(plan['cases'][i])
                    old.append(r)
    keys = [r['input_sha256'] for r in old]
    assert len(keys)==len(set(keys))==len(prior)==1424 and set(prior)==set(keys)
    return cases,old,[prior[key] for key in keys]


def branch(r):
    return r['estimated_mass']<=.8 and r['controller']['sampling']['measurement_delay_s']==.1


def design():
    cases,old,_ = pool()
    subset = [i for i,r in enumerate(old) if branch(r)]
    assert len(subset)==262
    worst = sorted(set(subset)-set(DIAG),key=lambda i:(-old[i]['nrmse'],i))
    amp = lambda i: cases[i]['config']['disturbance']['amplitude']
    screen = [i for i in worst if amp(i)<0][:12] + [i for i in worst if amp(i)>0][:6]
    screen += [i for i in worst if amp(i)==0][:4]+[i for i in worst if old[i]['family']=='interior'][:4]
    screen += sorted(worst,key=lambda i:(-old[i]['input_variation_rate'],i))[:6]
    return dict(diagnosis=DIAG, screen=list(dict.fromkeys(screen)), regression=sorted(set(subset+DIAG)))


def evaluate(stage, cases, ids, workers, version, **metadata):
    study.assert_sources(version)
    hashes = [digest(input_payload(c['config'])) for c in cases]
    assert cases and ids and len(hashes)==len(set(hashes)) and len(set(ids))==len(ids)
    folder = OUT/stage
    candidates = [candidate(cid) for cid in ids]
    jobs = study.jobs_for(folder, cases, [('preview', c['candidate_id'], c['parameters']) for c in candidates])
    random.Random(300111).shuffle(jobs)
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


def passing(rows):
    return [s['candidate_id'] for s in rank(rows) if s['passes']==s['cases']]


def develop(workers):
    version = sources()
    indices = design()
    cases,old,_ = pool()
    OUT.mkdir(exist_ok=True)
    def run(stage,ids,**kwargs):
        numbers = indices[stage]
        batch = [cases[i] for i in numbers]
        assert [digest(input_payload(c['config'])) for c in batch]==[old[i]['input_sha256'] for i in numbers]
        return evaluate(stage,batch,ids,workers,version,original_indices=numbers,**kwargs)
    first = run('diagnosis',list(OPTIONS))
    ids = sorted(passing(first))
    if not ids:
        return
    second = run('screen',ids)
    combined = [r for r in first if r['candidate_id'] in ids]+second
    data = dict(combined=rank(combined),eligible=passing(combined))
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
