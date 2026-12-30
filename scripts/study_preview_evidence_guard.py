"""Paired innovation-guard study. Registration, cohort and ranking are immutable."""
import argparse
import csv
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path
import random
from statistics import fmean

from study_preview_width_window import OUT as OLD, pool as old_pool, environment
from study_preview_repair import ROOT, study, atomic_json, digest, input_payload, read, sha, init_worker, rank, worker

OUT=ROOT/'outputs/preview-repair-08'
BASE=OLD/'frozen/selection.json'
PROTOCOL=ROOT/'docs/PREVIEW_REPAIR_08_PROTOCOL.md'
FACTORY=('preview_evidence_guard_mpc','PreviewEvidenceGuardMPC')
DIAG={'L':[1984,1985,1996,1997,1566,1666],'H':[1990,1991,2002,2003,861,1667]}
ARMS=list(range(41,52))


def sources():
    base=read(BASE)
    assert sha(BASE)==read(BASE.with_name('validation-receipt.json'))['frozen_selection_sha256']
    assert sha(BASE)=='c66a2247ef32d7f469283b1aa3ead3cdbe80174320308f182b6a07604f87fb99'
    assert environment()==base['environment']
    files=[Path(__file__),ROOT/'scripts/preview_evidence_guard_mpc.py',PROTOCOL,BASE,
           BASE.with_name('validation-receipt.json'),BASE.with_name('observed-input-index.json')]
    files += [OLD/name for name in ('development-pairs.json','fresh-pairs.json','delivery-checks.json',
             'observed-after-validation.json','regression-reuse.json','fresh-reuse.json',
             'development-metrics.csv','fresh-metrics.csv')]
    for phase in ['fresh','regression','challenge','long']:
        files += [OLD/phase/f for f in ('plan.json','results.json','independent-raw-audit.json')]
    return base['source_sha256']|{p.relative_to(ROOT).as_posix():sha(p) for p in files}


def candidate(cid):
    params=read(BASE)['chosen']['parameters'].copy()
    if cid!=34:
        a,b=divmod(cid-10000,100) if cid>10000 else (cid,cid)
        assert a in ARMS and b in ARMS
        params.update(light_arm=a,heavy_arm=b)
    return dict(candidate_id=cid,parameters=params)


def factory(cid):
    return ('preview_width_window_mpc','PreviewWidthWindowMPC') if cid==34 else FACTORY


def side(m,d):
    if d==.1:
        return 'L' if m<=.8 else 'H' if m>=1.5 else None


def branch(r):
    return side(r['estimated_mass'],r['controller']['sampling']['measurement_delay_s']) is not None


@lru_cache(None)
def pool():
    original=old_pool()[0]
    cases=original+read(OLD/'fresh/plan.json')['cases']
    pairs=read(OLD/'development-pairs.json')+read(OLD/'fresh-pairs.json')
    meta=[]
    for stage in ('development','fresh'):
        with (OLD/(stage+'-metrics.csv')).open(encoding='utf-8-sig',newline='') as f:
            meta.extend(csv.DictReader(f))
    assert len(cases)==len(pairs)==len(meta)==len(set(p['input_sha256'] for p in pairs))==2040
    assert [p['input_sha256'] for p in pairs]==[r['input_sha256'] for r in meta]
    return cases,pairs,meta


def design():
    cases,pairs,meta=pool()
    result={'diagnosis':DIAG['L']+DIAG['H']}
    for group in DIAG:
        scope=[i for i,r in enumerate(meta) if side(float(r['estimated_mass']),float(r['delay']))==group]
        assert set(DIAG[group])<=set(scope)
        seq=sorted(set(scope)-set(DIAG[group]),key=lambda i:(-pairs[i]['nrmse'][1],i))
        amp=lambda i:float(meta[i]['force'])
        quick=lambda i:float(meta[i]['width'])<=.8
        ids=[]
        for s in (True,False):
            ids.extend([i for i in seq if amp(i)<0 and quick(i)==s][:6])
        ids.extend([i for i in seq if amp(i)>0][:3])
        ids.extend([i for i in seq if not amp(i)][:2])
        ids.extend([i for i in seq if meta[i]['family']=='interior'][:2])
        ids.extend(sorted(seq,key=lambda i:(-pairs[i]['variation'][1],i))[:2])
        result['screen'+group]=list(dict.fromkeys(ids))
    return result


def reruns(plan):
    included=set(sum(plan.values(),[]))
    _,pairs,meta=pool()
    for i,r in enumerate(meta):
        if i in included or not side(float(r['estimated_mass']),float(r['delay'])):
            continue
        path=(ROOT/pairs[i]['traces'][1]).with_name('observer.csv')
        with path.open(encoding='utf-8-sig',newline='') as f:
            row=next(v for v in csv.DictReader(f) if v['sample_index']=='294')
        if row['reserve_active']=='True':
            included.add(i)
    assert len(included)<=900
    return sorted(included)


def evaluate(stage, cases, ids, workers, version, **metadata):
    study.assert_sources(version)
    hashes = [digest(input_payload(c['config'])) for c in cases]
    assert cases and ids and len(hashes)==len(set(hashes)) and len(set(ids))==len(ids)
    folder = OUT/stage
    candidates = [candidate(cid) for cid in ids]
    jobs = study.jobs_for(folder, cases, [('preview', c['candidate_id'], c['parameters']) for c in candidates])
    random.Random(320111).shuffle(jobs)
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
    print(stage,[(r["candidate_id"],r["passes"],r["cases"],round(100*r["worst_nrmse"],5)) for r in rank(records)],flush=True)
    return records


def scores(records):
    table=rank(records)
    for item in table:
        item['mean_nrmse']=fmean(r['nrmse'] for r in records if r['candidate_id']==item['candidate_id'])
    table.sort(key=lambda x:(x['cases']-x['passes'],x['worst_nrmse'],x['mean_nrmse'],x['worst_variation'],x['candidate_id']))
    return table


def qualified(records):
    return [r['candidate_id'] for r in scores(records) if r['passes']==r['cases']]


def block(first,g):
    return [r for r in first if (r['case_index']<6)==(g=='L')]


def choose(first,screen):
    data={}
    for group in DIAG:
        subset=block(first,group)
        keep=qualified(subset)[:3]
        total=[r for r in subset if r['candidate_id'] in keep]+screen.get(group,[])
        data[group]=dict(diagnosis=scores(subset),finalists=keep,combined=scores(total) if total else [],
                         eligible=qualified(total) if total else [])
    winners=[data[g]['eligible'] for g in DIAG]
    data['winner']=10000+100*winners[0][0]+winners[1][0] if all(winners) else None
    return data


def develop(workers):
    version=sources()
    OUT.mkdir(exist_ok=True)
    idx=design()
    cases,pairs,_=pool()
    def run(stage,ids,**extra):
        indices=idx[stage]
        batch=[cases[i] for i in indices]
        assert [digest(input_payload(c['config'])) for c in batch]==[pairs[i]['input_sha256'] for i in indices]
        return evaluate(stage,batch,ids,workers,version,original_indices=indices,**extra)
    first=run('diagnosis',ARMS)
    screen={}
    for group in DIAG:
        ids=qualified(block(first,group))[:3]
        if ids:
            screen[group]=run('screen'+group,ids)
    data=choose(first,screen)
    path=OUT/'shortlist.json'
    if path.exists():
        assert read(path)==data
    else:
        atomic_json(path,data)
    print('combined',data['winner'],flush=True)
    if data['winner']:
        idx['regression']=reruns(idx)
        run('regression',[data['winner']],shortlist_sha256=sha(path))


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    p=argparse.ArgumentParser()
    p.add_argument('--workers',type=int,default=16)
    develop(p.parse_args().workers)
