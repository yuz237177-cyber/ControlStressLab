"""Erratum to the registered audit driver. Preserve its independent physics and strip checks.

The original error-list deserializer inferred every shift_N from the first erroneous
record (0, int). Later values are non-integers. Compare the serialized cells directly.
"""
from concurrent.futures import ProcessPoolExecutor
import sys
from pathlib import Path
from compat_audit import (DEST,ROOT,OUT,GROUPS,verify,read,sha,rows,emit,raw,check_chunk)


def run():
    reg=read(DEST/'registration.json')
    verify(reg['files'])
    verify(read(OUT/'frozen/method.json')['files'])
    assert reg['first_lock']==sha(OUT/'frozen/method.json')
    old=read(ROOT/'outputs/log-replay-noise-02/observed-after-repeats.json')
    new={h for s in GROUPS for h in read(DEST/s/'plan.json')['input_sha256']}
    assert len(old)==7630 and len(new)==1200 and new.isdisjoint(old)
    assert set(read(DEST/'observed-after-compatibility.json'))==new.union(old)
    verify(read(DEST/'signal-hashes.json'))
    study=read(DEST/'decisions.json')
    assert study['registration']==sha(DEST/'registration.json') and study['inputs']==sha(DEST/'signal-hashes.json')
    assert study['sealed']>reg['created']
    result=read(DEST/'summary.json')
    assert result['decisions']==sha(DEST/'decisions.json')
    records=rows(DEST/'pairs.csv')
    sealed={(v['source'],v['target']):v for v in study['decisions']}
    assert len(records)==len(study['decisions'])==len(sealed)==960
    assert len({(int(v['index']),v['stage']) for v in records})==960
    assert [{k:str(v) for k,v in r.items()} for r in result['errors']]==[r for r in records if int(r['incorrect'])]
    for r in records:
        assert all(str(v)==r[k] for k,v in sealed[r['source'],r['target']].items())
    totals=rows(DEST/'groups.csv')
    assert len(result['groups'])==len(totals)==4
    for group,summary in zip(result['groups'],totals):
        assert {k:str(v) for k,v in group.items()}==summary
        g=[v for v in records if v['stage']==group['stage']]
        assert len(g)==group['n']==240
        for k in ('conflict','grid_conflict','nominal_conflict','incorrect'):
            assert sum(int(v[k]) for v in g)==group[k]
    with ProcessPoolExecutor(max_workers=8) as pool:
        batches=dict(zip(GROUPS,pool.map(raw,GROUPS)))
        print('verified 1200 simulations',flush=True)
        checks=list(pool.map(check_chunk,range(8)))
    files={k:sha(DEST/k) for k in ('registration.json','signal-hashes.json','decisions.json','summary.json',
                                 'pairs.csv','groups.csv','observed-after-compatibility.json')}
    audit=dict(passed=True,records=1200,pairs=960,batches=batches,python=sys.version.split()[0],
               max_ratio_diff=max(v[0] for v in checks),max_interp_fraction=max(v[1] for v in checks),files=files,
               erratum='Compare error list as serialized cells. First shift_N is integer 0, others may be decimal.',
               driver_sha256=sha(Path(__file__)))
    emit(DEST/'independent-check.json',audit)
    print('verified 960 decisions',audit['max_ratio_diff'],audit['max_interp_fraction'])


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    run()
