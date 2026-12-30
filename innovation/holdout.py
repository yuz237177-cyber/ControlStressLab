"""Freeze the replay method, then create prospective inputs and independent simulations."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import random
import sys
from unittest.mock import patch

from lab_io import ROOT, OUT, OLD, NAMES, now, sha, check, read, write, manifest, params, require_frozen

sys.path.insert(0,str(ROOT/'scripts'))
import study_preview_tenth_second as study
from controlstresslab.tuning_protocol import input_payload, digest


def freeze():
    import numpy, scipy
    target=OUT/'frozen/method.json'
    if target.exists():
        return require_frozen()
    assert not (OUT/'fresh').exists()
    reg=read(OUT/'registration.json')
    d=OUT/'development'
    check(reg['files'])
    check(read(d/'scored.json')['files'])
    check(read(d/'signal-hashes.json'))
    assert read(d/'predictions.json')['pairs']==6700
    validation=read(d/'development-check.json')
    assert validation['passed'] and validation['tests']==11
    assert validation['independent_sha256']==sha(d/'independent-check.json')
    assert validation['source_sha256']==sha(ROOT/'innovation/test_replay.py')
    assert read(d/'independent-check.json')['source_sha256']==sha(ROOT/'innovation/independent.py')
    files=[OUT/'registration.json',d/'scored.json',d/'predictions.json',d/'development-check.json',d/'independent-check.json',
           ROOT/'scripts/study_preview_tenth_second.py',ROOT/'scripts/preview_fast_pulse_mpc.py',
           ROOT/'scripts/preview_pulse_mpc.py',ROOT/'scripts/preview_bank_mpc.py',
           ROOT/'scripts/check_compensation_evidence.py',ROOT/'scripts/audit_preview_tenth_second.py',
           ROOT/'scripts/audit_preview_convex.py']
    files.extend(ROOT/'innovation'/n for n in ('score.py','holdout.py','independent.py','test_replay.py'))
    hashes=reg['files']|manifest(files)
    write(target,dict(frozen_utc=now(),status='prediction_method_only',new_inputs_not_generated=True,
        files=hashes,python=sys.version.split()[0],numpy=numpy.__version__,scipy=scipy.__version__,
        reference='paired sensor and applied-force trajectories, no legacy tracking gate'),immutable=True)
    return require_frozen()


def fresh_cases():
    lock=require_frozen()
    previous=read(OLD/'observed-after-development.json')
    assert len(previous)==5950
    rng=random.Random(361101)
    cases=[]
    for d in range(6):
        for i in range(4):
            for j,interval in enumerate([(-2,-1),(-1,-.15),(0,0),(.15,1),(1,2)]):
                for rep in range(2):
                    m=.5+1.3*(i+rng.random())/4
                    a=rng.uniform(*interval) if j!=2 else 0.
                    s=rng.randint(60,390)/50
                    w=rng.randint(30,120)/50
                    config=study.case(m,d/50,a,s,w,362001+len(cases))
                    key=digest(input_payload(config))
                    cases.append(dict(family='prospective',delay=d,stratum=[d,i,j,rep],
                                      config=config,input_sha256=key))
    keys=[c['input_sha256'] for c in cases]
    assert len(set(keys))==len(cases)==240 and set(keys).isdisjoint(previous)
    d=OUT/'fresh'
    plan=dict(frozen_sha256=lock,previous_count=len(previous),overlap=0,expected_runs=960,
              cases=cases,input_sha256=keys,controllers=params())
    if (d/'plan.json').exists():
        assert read(d/'plan.json')==plan
    else:
        write(d/'plan.json',plan,immutable=True)
    previous.update({k:'log-replay-01/fresh' for k in keys})
    write(OUT/'observed-after-replay.json',previous,immutable=True)
    return cases


def single(job):
    folder=Path(job['folder'])
    if folder.exists():
        record=read(folder/'result.json')
        assert sha(folder/'trace.csv')==record['trace_sha256']
        assert read(folder/'config.json')==job['config']
    else:
        controller=study.controller_for(job['method'],job['parameters'])
        with patch.object(study,'OUT',OUT),patch.object(study,'controller_for',lambda *_:controller):
            record=study.worker(job)
    assert all(record[k]==job[k] for k in ('method','parameters','case_index','candidate_id','family'))
    return record


def simulate(workers):
    cases=fresh_cases()
    conf=params()
    jobs=study.jobs_for(OUT/'fresh',cases,[(k,j+1,conf[k]) for j,k in enumerate(NAMES)])
    results=[]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for record in pool.map(single,jobs,chunksize=3):
            assert record['input_sha256']==cases[record['case_index']]['input_sha256']
            assert record['status']=='completed'
            results.append(record)
            if len(results)%240==0:
                print('new independent simulations',len(results),'/',len(jobs),flush=True)
    assert require_frozen()==read(OUT/'fresh/plan.json')['frozen_sha256']
    write(OUT/'fresh/results.json',results,immutable=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=('freeze','simulate'))
    parser.add_argument('--workers',type=int,default=8)
    args=parser.parse_args()
    if not __debug__:
        raise RuntimeError('Assertions required')
    if args.action=='freeze':
        print('Frozen replay method',freeze())
    else:
        simulate(args.workers)
