"""Strip privileged columns from completed simulations before prediction."""
import argparse
import csv
from pathlib import Path
from lab_io import ROOT, OLD, OUT, CONFIG, PROTOCOL, NAMES, sha, manifest, check, rows, save_csv, read, write, now, require_frozen
from log_replay import HEADER, STEPS


def prep_development():
    src=OLD/'short-runs.csv'
    check(read(OLD/'delivery-checks.json')['files'])
    files=[PROTOCOL, CONFIG, Path(__file__), ROOT/'innovation/log_replay.py',
           ROOT/'innovation/lab_io.py',ROOT/'innovation/forecast.py',src,
           OLD/'observed-after-development.json',OLD/'delivery-checks.json']
    files.extend((ROOT/'src/controlstresslab').glob('*.py'))
    if not (OUT/'registration.json').exists():
        write(OUT/'registration.json',dict(created=now(),files=manifest(files),
               phase='development',new_cases_not_generated=True),immutable=True)
    check(read(OUT/'registration.json')['files'])
    assert manifest(files)==read(OUT/'registration.json')['files']
    return [dict(index=int(v['index']),source=v['method'],delay=round(50*float(v['delay'])),
                 key=v['input_sha256'],path=(OLD/v['trace']).relative_to(ROOT).as_posix(),
                 trace_sha256=v['trace_sha256']) for v in rows(src) if v['method'] in (*NAMES,'C34')]


def prep_new():
    lock=require_frozen()
    folder=OUT/'fresh'
    plan=read(folder/'plan.json')
    assert plan['frozen_sha256']==lock
    records=read(folder/'results.json')
    assert len(records)==plan['expected_runs']==960
    return [dict(index=r['case_index'],source=r['method'],key=r['input_sha256'],
                 delay=plan['cases'][r['case_index']]['delay'],
                 path=(OUT/r['trace_file']).relative_to(ROOT).as_posix(), trace_sha256=r['trace_sha256'])
            for r in records]


def prepare(stage):
    records=prep_development() if stage=='development' else prep_new()
    out=OUT/stage
    if (out/'predictions.json').exists():
        check(read(out/'signal-hashes.json'))
        print(stage,'already sealed')
        return
    samples=[]
    files=[]
    for r in records:
        path=ROOT/r['path']
        assert sha(path)==r['trace_sha256']
        data=rows(path)
        assert len(data)==STEPS+1 and data[STEPS]['applied_input']==''
        name=f"{r['source']}-{r['index']:03}.csv"
        signal=out/'signals'/name
        save_csv(signal,[{k:v[k] for k in HEADER} for v in data[:STEPS]])
        files.append(signal)
        samples.append(dict(index=r['index'],source=r['source'],delay=r['delay'],file=name))
    n=670 if stage=='development' else 240
    assert len({r['key'] for r in records})==n
    assert len(files)==len(set(files))==n*(5 if stage=='development' else 4)
    save_csv(out/'truth-index.csv',records)
    write(out/'jobs.json',samples,immutable=True)
    write(out/'signal-hashes.json',manifest(files+[out/'jobs.json',out/'truth-index.csv']),immutable=True)
    print(stage,len(files),'stripped source logs, no output, noise, mass or disturbance columns',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('stage',choices=('development','fresh'))
    prepare(parser.parse_args().stage)
