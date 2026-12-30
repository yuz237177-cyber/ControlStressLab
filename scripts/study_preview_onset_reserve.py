"""Matched C20/raised-cosine reserve study. A new directory per phase."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import platform
import random

import clarabel
import numpy
import scipy

from study_preview_repair import ROOT, MARGIN, study, digest, input_payload, read, sha, init_worker, rank, atomic_json, worker
from study_preview_persistence import OUT as C20

OUT = ROOT/'outputs/preview-repair-05'
BASE = C20/'frozen/selection.json'
PEAKS = {21: .008, 22: .014, 23: .020}
PROTOCOL = ROOT/'docs/PREVIEW_REPAIR_05_PROTOCOL.md'


def environment():
    return dict(python=platform.python_version(), numpy=numpy.__version__, scipy=scipy.__version__,
                clarabel=clarabel.__version__)


def sources():
    original = read(BASE)
    receipt = read(BASE.with_name('validation-receipt.json'))
    assert receipt['frozen_selection_sha256'] == sha(BASE)
    assert original['environment'] == environment()
    files = [Path(__file__), ROOT/'scripts/preview_onset_reserve_mpc.py', PROTOCOL, BASE,
             BASE.with_name('validation-receipt.json'), BASE.with_name('observed-input-index.json')]
    for phase in ('regression','fresh','long'):
        files.extend(C20/phase/f for f in ('plan.json','results.json','independent-raw-audit.json'))
    return original['source_sha256'] | {p.relative_to(ROOT).as_posix():sha(p) for p in files}


def candidate(cid):
    c = read(BASE)['chosen']['parameters']
    if cid != 20:
        c = dict(c, reserve_peak_m=PEAKS[cid])
    return dict(candidate_id=cid, parameters=c)


def evaluate(phase, cases, ids, workers, version, **extra):
    study.assert_sources(version)
    assert cases and ids and len(set(ids)) == len(ids)
    hashes = [digest(input_payload(c['config'])) for c in cases]
    assert len(hashes) == len(set(hashes))
    folder = OUT/phase
    folder.mkdir()
    candidates = [candidate(i) for i in ids]
    jobs = study.jobs_for(folder, cases, [('preview', c['candidate_id'], c['parameters']) for c in candidates])
    random.Random(290111).shuffle(jobs)
    for job in jobs:
        if job['candidate_id'] == 20:
            job.update(factory_module='preview_persistence_mpc',factory_class='PreviewPersistenceMPC')
        else:
            job.update(factory_module='preview_onset_reserve_mpc',factory_class='PreviewOnsetReserveMPC')
    atomic_json(folder/'plan.json',dict(created=study.now(), expected_runs=len(jobs), cases=cases,
        input_sha256=hashes, candidates=candidates, source_sha256=version, environment=environment(),
        labels={str(i): '原方案' if i == 20 else f'{PEAKS[i]*1000:g} mm' for i in ids},
        order=[Path(job['folder']).name for job in jobs], **extra))
    rows = []
    with ProcessPoolExecutor(max_workers=min(workers,len(jobs)), initializer=init_worker, initargs=(OUT,)) as pool:
        for result in pool.map(worker,jobs):
            assert result['input_sha256'] == hashes[result['case_index']]
            rows.append(result)
            if len(rows)%48 == 0 or len(rows)==len(jobs):
                print(phase, len(rows), '/', len(jobs), 'outside gates',sum(not r['passed'] for r in rows),flush=True)
    assert {(r['candidate_id'],r['case_index']) for r in rows} == {(cid,i) for cid in ids for i in range(len(cases))}
    atomic_json(folder/'results.json',rows)
    study.assert_sources(version)
    scores = rank(rows)
    atomic_json(folder/'summary.json',dict(candidates=scores,results_sha256=sha(folder/'results.json'),
                                         plan_sha256=sha(folder/'plan.json')))
    print(phase,scores,flush=True)
    return rows


def pool_cases():
    pairs = []
    for phase in ('regression','fresh'):
        audit = read(C20/phase/'independent-raw-audit.json')
        assert audit['passed']
        for name in ('plan.json','results.json'):
            assert sha(C20/phase/name)==audit['files_sha256'][f'{phase}/{name}']
        cases = read(C20/phase/'plan.json')['cases']
        sorted_rows = sorted(read(C20/phase/'results.json'),key=lambda r:r['case_index'])
        for r in sorted_rows:
            if r['candidate_id']==20:
                pairs.append((r,cases[r['case_index']]))
    assert len(pairs)==len({r['input_sha256'] for r,c in pairs})==1132
    return pairs


def designs():
    pairs = pool_cases()
    def config(i):
        return pairs[i][1]['config']
    def d(i):
        return config(i)['disturbance']
    worst = sorted(range(len(pairs)), key=lambda i:-pairs[i][0]['nrmse'])
    fails = [i for i in worst if not pairs[i][0]['passed']]
    assert len(fails)==4
    selected = list(fails)
    for i in fails:
        alt = [j for j in worst if config(j)['plant']==config(i)['plant'] and
               config(j)['conditions']==config(i)['conditions'] and
               all(d(j)[k]==d(i)[k] for k in ('start_s','amplitude')) and
               d(j)['pulse_width_s']!=d(i)['pulse_width_s']]
        assert len(alt)==1
        selected.extend(alt)
    selected.extend([55,62,91,next(i for i in worst if d(i)['amplitude']>0),70,95,658])
    for i in (55,62,91,70,95):
        assert pairs[i][0]['input_sha256']==read(MARGIN/'plan.json')['input_sha256'][i]
    late = [i for i in worst if d(i)['amplitude']==-2. and d(i)['start_s']==7.8 and
            config(i)['conditions']['measurement_delay_s']==.1 and config(i)['plant']['mass_kg'] in (.5,1.8)]
    screened = late + [i for i in worst if d(i)['start_s']==1.2 and d(i)['amplitude']!=0][:8]
    screened += [i for i in worst if d(i)['amplitude']>0][:8]
    screened += [i for i in worst if pairs[i][0]['family']=='interior'][:8]
    screened += sorted(worst,key=lambda i:-pairs[i][0]['input_variation_rate'])[:8]
    return [c for r,c in pairs], list(dict.fromkeys(selected)), [i for i in dict.fromkeys(screened) if i not in selected]


def develop(workers):
    version=sources()
    cases, first, second=designs()
    OUT.mkdir()
    rows=evaluate('diagnosis',[cases[i] for i in first],list(PEAKS),workers,version,original_indices=first)
    eligible=sorted(s['candidate_id'] for s in rank(rows) if s['passes']==s['cases'])
    if not eligible:
        return
    screen=evaluate('screen',[cases[i] for i in second],eligible,workers,version,original_indices=second)
    combined=rank([r for r in rows if r['candidate_id'] in eligible]+screen)
    qualified=[s['candidate_id'] for s in combined if s['passes']==s['cases']]
    atomic_json(OUT/'shortlist.json',dict(combined=combined,eligible=qualified))
    if qualified:
        evaluate('regression',cases,qualified[:1],workers,version,shortlist_sha256=sha(OUT/'shortlist.json'))


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Do not use -O for evidence generation')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workers',type=int,default=16)
    develop(parser.parse_args().workers)
