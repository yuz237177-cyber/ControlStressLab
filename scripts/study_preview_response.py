"""Registered light response ablations. Old controls are read only."""
import csv
from pathlib import Path
from unittest.mock import patch
import study_preview_evidence_guard as engine
from study_preview_repair import ROOT,study,sha,read,input_payload,digest,atomic_json

OLD=ROOT/'outputs/preview-breadth-09'
OUT=ROOT/'outputs/preview-response-10'
IDS=[236,1248,1984,1996]+[2040+i for i in (35,37,38,39,41,77,79,80,81,83,296,317,402,403,420,438,456,478,480,483,492,512,588,619)]
MODES=[52,53,54,55]
PARAMS=engine.candidate(14546)['parameters']


def arm(cid):
    assert cid in MODES
    return dict(candidate_id=cid,parameters=dict(PARAMS,response_mode=cid))


def main():
    receipt=read(OLD/'delivery-checks.json')
    assert receipt['checks_passed']
    version=read(OLD/'design.json')['source_sha256'].copy()
    for name in ('docs/PREVIEW_RESPONSE_10_PROTOCOL.md','scripts/preview_response_mpc.py',
                 'scripts/study_preview_response.py','outputs/preview-breadth-09/delivery-checks.json',
                 'outputs/preview-breadth-09/development-metrics.csv','outputs/preview-breadth-09/observed-after-development.json'):
        version[name]=sha(ROOT/name)
        if name in receipt['files']:
            assert version[name]==receipt['files'][name]
    with (OLD/'development-metrics.csv').open(encoding='utf-8-sig',newline='') as f:
        records=list(csv.DictReader(f))
    seen=read(OLD/'observed-after-development.json')
    assert len(seen)==5950 and len(IDS)==len(set(IDS))==28
    cases=[]
    for i in IDS:
        row=records[i]
        assert int(row['index'])==i and row['input_sha256'] in seen
        for method in ('C34','C14546'):
            p=ROOT/row[method+'_trace']
            info=read(p.with_name('result.json'))
            assert sha(p)==info['trace_sha256'] and info['input_sha256']==row['input_sha256']
            assert float(row[method+'_nrmse'])==info['nrmse']
            for q in (p,p.with_name('result.json'),p.with_name('config.json')):
                version[q.relative_to(ROOT).as_posix()]=sha(q)
        config=read(p.with_name('config.json'))
        assert digest(input_payload(config))==row['input_sha256']
        assert float(row['estimate'])<=.8 and float(row['delay'])==.1
        cases.append(dict(family='response',global_index=i,config=config,baseline=row))
    study.assert_sources(version)
    OUT.mkdir(exist_ok=True)
    with patch.object(engine,'OUT',OUT),patch.object(engine,'candidate',arm),patch.object(
          engine,'factory',lambda cid:('preview_response_mpc','PreviewResponseMPC')):
        engine.evaluate('screen',cases,MODES,16,version,purpose='development_screen_only')


if __name__=='__main__':
    main()
