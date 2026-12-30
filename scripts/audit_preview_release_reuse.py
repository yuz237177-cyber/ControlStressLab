"""Independent branch identity checks for C22 traces outside the intervention domain."""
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
OUT = ROOT/'outputs/preview-repair-06'
OLD = ROOT/'outputs/preview-repair-05'


def verify(root,stage):
    audit = read(root/stage/'independent-raw-audit.json')
    assert audit['passed'] and audit['python']=='3.9.13'
    for name,value in audit['audit_sha256'].items():
        assert sha(ROOT/'scripts'/name)==value
    files = audit['files_sha256']
    for name in ('results.json','plan.json'):
        assert sha(root/stage/name)==files[stage+'/'+name]
    records = read(root/stage/'results.json')
    for r in sorted(records,key=lambda x:x['case_index']):
        if r['candidate_id']!=22:
            continue
        path = root/r['trace_file']
        for name in ('trace.csv','observer.csv','result.json','input.json','config.json'):
            file = path.with_name(name)
            assert sha(file)==files[file.relative_to(root).as_posix()]
        assert read(path.with_name('result.json'))==r
        assert sha(path)==r['trace_sha256']
        yield r,path


def check(r,path):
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
    assert delay!=.10 or mass>.8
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
    return dict(input_sha256=r['input_sha256'],trace_sha256=r['trace_sha256'],
                source=path.relative_to(ROOT).as_posix(),estimated_mass=mass,delay_s=delay,
                nrmse=err,variation=rate,clip_fraction=clips,bound_occupancy=bound,passed=r['passed'])


def run(stage):
    assert stage in ('regression','fresh')
    origin = [(OLD,'regression'),(OLD,'fresh')] if stage=='regression' else [(OUT,'fresh')]
    independent = 'regression' if stage=='regression' else 'challenge'
    rerun = set(read(OUT/independent/'plan.json')['input_sha256'])
    entries,seen = [],set()
    for root,phase in origin:
        for row,path in verify(root,phase):
            key = row['input_sha256']
            assert key not in seen
            seen.add(key)
            if key not in rerun:
                entries.append(check(row,path))
    assert rerun<=seen and len(entries)+len(rerun)==len(seen)==(1424 if stage=='regression' else 292)
    result = dict(passed=True,python=sys.version.split()[0],script_sha256=sha(Path(__file__)),
                  total=len(seen),rerun=len(rerun),reused=len(entries),
                  origin_audits={str((root/phase).relative_to(ROOT).as_posix()):sha(root/phase/'independent-raw-audit.json')
                                 for root,phase in origin},entries=entries)
    target = OUT/(stage+'-reuse.json')
    if target.exists():
        assert read(target)==result
    else:
        with target.open('x',encoding='utf-8') as f:
            json.dump(result,f,indent=2,allow_nan=False)
    print(stage,{k:v for k,v in result.items() if k!='entries'})


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    run(sys.argv[1])
