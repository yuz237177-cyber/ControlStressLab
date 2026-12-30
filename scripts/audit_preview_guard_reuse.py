"""Verify prior audits, immutable paired inputs, causal prefixes and inactive branches."""
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import os
for var in ('MKL_NUM_THREADS','OPENBLAS_NUM_THREADS','OMP_NUM_THREADS'):
    os.environ[var]='1'

import csv
import json
import math
from pathlib import Path
import sys

from audit_preview_tenth_second import read, rows, sha, identity

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'outputs/preview-repair-08'
OLD = ROOT/'outputs/preview-repair-07'
BASE = OLD/'frozen/selection.json'


@lru_cache(None)
def manifest(folder):
    path = folder/'independent-raw-audit.json'
    audit = read(path)
    assert audit['passed'] and audit['python']=='3.9.13'
    for name,value in audit['audit_sha256'].items():
        assert sha(ROOT/'scripts'/name)==value
    for name in ('plan.json','results.json'):
        assert sha(folder/name)==audit['files_sha256'][folder.name+'/'+name]
    if folder.parent!=OUT:
        frozen = read(BASE)
        receipt = read(BASE.with_name('validation-receipt.json'))
        assert sha(BASE)==receipt['frozen_selection_sha256']
        if folder.parent!=OLD:
            expected = frozen['source_sha256'][path.relative_to(ROOT).as_posix()]
        elif folder.name=='regression':
            expected = frozen['development_sha256'][path.relative_to(OLD).as_posix()]
        else:
            expected = receipt['audit_sha256'][folder.name]
        assert sha(path)==expected
    return audit['files_sha256']


def verify(job):
    source,key,rerun,cohort = job
    path = ROOT/source
    folder = path.parents[1]
    files = manifest(folder)
    for name in ('trace.csv','observer.csv','config.json','result.json','input.json'):
        file = path.with_name(name)
        assert sha(file)==files[file.relative_to(folder.parent).as_posix()]
    r = read(path.with_name('result.json'))
    assert r['input_sha256']==key and r['trace_sha256']==sha(path)
    assert r['candidate_id'] in (22,29,34)
    assert folder.parent/r['trace_file']==path
    p = read(path.with_name('input.json'))
    assert identity(p)==r['input_sha256']
    log = rows(path.with_name('observer.csv'))
    raw = rows(path)
    assert len(log)==600 and len(raw)==601 and r['status']=='completed'
    mass = float(log[45]['estimated_mass'])
    assert mass==r['estimated_mass'] and all(float(v['estimated_mass'])==mass and
            v['mass_frozen']=='True' for v in log[46:])
    delay = p['measurement_delay_s']
    assert delay==r['controller']['sampling']['measurement_delay_s']
    # Only the light branch of C29 can differ from C22. The C34 window
    # additionally requires a run of 10 strong negative estimates.
    light=delay==.10 and mass<=.8
    eligible=delay==.10 and (mass<=.8 or mass>=1.5)
    assert not light or r['candidate_id'] in (29,34)
    forces=[float(v['estimated_disturbance']) for v in log]
    if light and r['candidate_id']==29:
        assert not any(max(forces[i:i+10])<=-1.25 for i in range(591))
    confirmed=any(min(map(abs,forces[i:i+10]))>=.75 for i in range(285))
    assert all(v['reserve_active']==str(not confirmed) for v in log[294:])
    b=294 if eligible and not confirmed else None
    prefix = None
    if rerun:
        current = OUT/rerun
        record = read(current.with_name('result.json'))
        assert record['input_sha256']==key and sha(current)==record['trace_sha256']
        first = 600 if b is None else b
        assert first>45
        prefix = first
        with path.open('rb') as x, current.open('rb') as y:
            for _ in range(first+1):
                assert x.readline()==y.readline()
        if b is None:
            assert r['trace_sha256']==record['trace_sha256']
    else:
        assert b is None
        if cohort=='fresh':
            assert not eligible
    assert not any(v['reserve_active']=='True' for v in log[:294])
    assert all(v['solver_success']=='True' and 0<=float(v['first_move_KKT_residual'])<=1e-7 for v in log)
    assert all(v['transition_completed']==v['action_taken']=='True' for v in raw[:-1])
    scored = raw[25:600]
    err = math.sqrt(math.fsum((float(v['output'])-.5)**2 for v in scored)/575)/.5
    u = [float(v['applied_input']) for v in scored]
    rate = math.fsum(abs(b-a) for a,b in zip(u,u[1:]))/57.5
    clips = sum(abs(float(v['requested_input'])-a)>1e-10 for v,a in zip(scored,u))/575
    bound = sum(abs(a)>=5-1e-8 for a in u)/575
    for x,y in ((err,r['nrmse']),(rate,r['input_variation_rate']),(clips,r['metrics']['saturation_fraction']),
                (bound,r['bound_occupancy'])):
        assert abs(x-y)<1e-11
    assert (err<=.05 and rate<=2 and clips<=.1)==r['passed']
    return dict(rerun=rerun,eligible=eligible,anchor=b,prefix_actions=prefix,input_sha256=r['input_sha256'],trace_sha256=r['trace_sha256'],
                source=path.relative_to(ROOT).as_posix(),estimated_mass=mass,delay_s=delay,
                nrmse=err,variation=rate,clip_fraction=clips,bound_occupancy=bound,passed=r['passed'])



def run(stage,workers=5):
    assert sys.version_info[:3]==(3,9,13) and stage in ('regression','fresh')
    if stage=='regression':
        selection = read(BASE)
        receipt = read(BASE.with_name('validation-receipt.json'))
        assert sha(OLD/'development-pairs.json')==selection['development_sha256']['development-pairs.json']
        assert sha(OLD/'fresh-pairs.json')==receipt['paired_sha256']
        pairs = read(OLD/'development-pairs.json')+read(OLD/'fresh-pairs.json')
        paths = [(p['traces'][1],p['input_sha256']) for p in pairs]
        phase = stage
    else:
        baseline = sorted(read(OUT/'fresh/results.json'),key=lambda r:r['case_index'])
        paths = [((OUT/r['trace_file']).relative_to(ROOT).as_posix(),r['input_sha256']) for r in baseline]
        phase = 'challenge'
    keys = [k for _,k in paths]
    assert len(set(keys))==len(paths)==(2040 if stage=='regression' else 356)
    plan = read(OUT/phase/'plan.json')
    assert [keys[i] for i in plan['original_indices']]==plan['input_sha256']
    cid = plan['candidates'][0]['candidate_id']
    reruns = {k:'%s/preview-c%d-%03d/trace.csv'%(phase,cid,i) for i,k in enumerate(plan['input_sha256'])}
    assert len(reruns)==plan['expected_runs']
    jobs = [(p,k,reruns.get(k),stage) for p,k in paths]
    audits = {(ROOT/p).parents[1] for p,_ in paths}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        entries = list(pool.map(verify,jobs,chunksize=12))
    assert keys==[e['input_sha256'] for e in entries]
    result = dict(passed=True,python=sys.version.split()[0],script_sha256=sha(Path(__file__)),
                  total=len(keys),rerun=len(reruns),reused=len(keys)-len(reruns),
                  eligible=sum(e['eligible'] for e in entries),
                  confirmed=sum(e['anchor'] is not None for e in entries),
                  origin_audits={p.relative_to(ROOT).as_posix():sha(p/'independent-raw-audit.json')
                                 for p in sorted(audits)},entries=entries)
    if stage=='regression':
        assert result['eligible']==848 and result['confirmed']<=len(reruns)<=900
    else:
        assert result['eligible']==len(reruns)
    target = OUT/(stage+'-reuse.json')
    if target.exists():
        assert read(target)==result
    else:
        with target.open('x',encoding='utf-8') as f:
            json.dump(result,f,indent=2,allow_nan=False)
    print(stage,{k:v for k,v in result.items() if k not in ('entries','origin_audits')})


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    run(sys.argv[1])
