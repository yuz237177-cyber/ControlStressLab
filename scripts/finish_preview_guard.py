"""Resume a completed development batch. Never advance on an unverified or failed run."""
import argparse
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import time

import advance_preview_evidence_guard as phase
from advance_preview_evidence_guard import ROOT,OUT,DEV,read,sha,save,FILE,FROZEN,checked_phase


def external(script,*args,audit=False):
    env=os.environ.copy()
    if audit:
        env.pop('PYTHONPATH',None)
        env.update(PYTHONUTF8='1',MKL_NUM_THREADS='1',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
    cmd=[r'D:\anaconda\python.exe' if audit else sys.executable,str(ROOT/'scripts'/script),*map(str,args)]
    subprocess.run(cmd,cwd=ROOT,check=True,env=env)


def wait_for(paths):
    for _ in range(480):
        if all(p.is_file() for p in paths):
            return
        time.sleep(5)
    raise RuntimeError('Pending inputs or independent checks. Inspect the earlier worker logs.')


def audit(stage):
    external('audit_preview_evidence_guard.py',OUT/stage,'--workers',6,audit=True)
    external('check_preview_guard_gap.py',stage,'--workers',4,audit=True)


def validated():
    for name in DEV:
        plan,results=checked_phase(OUT,name)
        assert plan['source_sha256']==phase.sources()
        assert read(OUT/(name+'-gap-check.json'))['audit_sha256']==sha(OUT/name/'independent-raw-audit.json')
    _,allrows,pairs=phase.combine('regression',results)
    assert len(allrows)==2040
    save(OUT/'development-pairs.json',pairs)
    bad=[p['index'] for p in pairs if not p['passed'][1]]
    summary=dict(completed=True,passed=not bad,cases=len(pairs),failed_indices=bad,
                 winner=read(OUT/'shortlist.json')['winner'],summary=phase.summary(allrows),
                 pairs_sha256=sha(OUT/'development-pairs.json'),
                 independent_audits={name:sha(OUT/name/'independent-raw-audit.json') for name in DEV})
    save(OUT/'development-check.json',summary)
    print('verified development',summary['summary'],bad,flush=True)
    return not bad


def run(wait):
    if wait:
        wait_for([OUT/'regression-reuse.json',OUT/'regression-gap-check.json',OUT/'regression/independent-raw-audit.json'])
    else:
        for name in DEV:
            if not (OUT/(name+'-gap-check.json')).exists():
                audit(name)
        if not (OUT/'regression-reuse.json').is_file():
            external('audit_preview_guard_reuse.py','regression',audit=True)
    if validated():
        if not FILE.exists():
            phase.freeze()
        snap=phase.checked()
        with ThreadPoolExecutor(max_workers=2) as tasks:
            checks=[]
            for name,n in [('fresh',17),('challenge',14),('long',12)]:
                phase.launch(name,n)
                checks.append(tasks.submit(audit,name))
                if name=='challenge':
                    checks[0].result()
                    checks.append(tasks.submit(external,'audit_preview_guard_reuse.py','fresh',audit=True))
            for future in checks:
                future.result()
        phase.receipt()
        pairs=read(OUT/'fresh-pairs.json')
        worst=max(range(len(pairs)),key=lambda i:pairs[i]['nrmse'][1])
        for i in dict.fromkeys([worst,268,275]):
            output=OUT/f'replay-{i}'
            if not output.exists():
                external('run_preview_010.py','--profile',FROZEN/'research-replay-only.json',
                         '--case',OUT/f'fresh/preview-c34-{i:03d}/config.json','--output',output)
            assert sha(output/'trace.csv')==sha(ROOT/pairs[i]['traces'][1])
            assert read(output/'run.json')['input_sha256']==pairs[i]['input_sha256']
    else:
        assert not FILE.exists() and not (OUT/'fresh').exists()
        print('Stopped before freeze, development failures saved.',flush=True)
    external('report_preview_evidence_guard.py')


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    parser=argparse.ArgumentParser()
    parser.add_argument('--wait',action='store_true')
    run(parser.parse_args().wait)
