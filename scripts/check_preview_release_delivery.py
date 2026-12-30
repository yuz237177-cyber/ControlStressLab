"""Verify the local sixth study bundle without changing any frozen artifact."""
import csv
import json
from pathlib import Path
import re
from xml.etree import ElementTree as ET

from PIL import Image

from advance_preview_release import (FILE, FROZEN, checked, checked_phase, old_index,
                                     long_pass, save, fresh_design)
from study_preview_release import (ROOT, OUT, OLD, BASE, read, sha, atomic_json,
                                   digest, input_payload, study)


def csv_rows(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def main():
    if not __debug__:
        raise RuntimeError('Assertions required')
    snap = checked()
    assert snap['chosen']['candidate_id']==29
    assert sha(BASE)=='2538a051f8112ea57c54b135968406b229eb515ca6a7077de7e4a949cd6b49d2'
    study.assert_sources(read(BASE)['source_sha256'])
    receipt = read(FROZEN/'validation-receipt.json')
    assert receipt['frozen_selection_sha256']==sha(FILE)
    assert read(FROZEN/'research-replay-only.json')['evidence']['validation_receipt_sha256']==sha(FROZEN/'validation-receipt.json')
    short,long = fresh_design()
    index = old_index()
    records = {}
    audits = read(OUT/'audit-totals.json')
    files = set()
    gap_bounds = []
    for phase in ('diagnosis','screen','regression','fresh','challenge','long'):
        plan,records[phase] = checked_phase(OUT,phase)
        folder = OUT/phase
        audit = read(folder/'independent-raw-audit.json')
        assert all(audit[k]==v for k,v in audits[phase].items())
        gap = read(OUT/(phase+'-gap-check.json'))
        assert gap['source_sha256']==sha(ROOT/'scripts/check_preview_release_gap.py')
        assert gap['audit_sha256']==sha(folder/'independent-raw-audit.json')
        assert gap['samples']==audit['extra_gap_checks']
        gap_bounds.append(gap['max_quadratic'])
        if phase in ('fresh','challenge','long'):
            assert sha(folder/'independent-raw-audit.json')==receipt['audit_sha256'][phase]
            assert plan['created']>snap['created'] and plan['frozen_selection_sha256']==sha(FILE)
        else:
            assert plan['created']<snap['created']
        if phase in ('fresh','long'):
            assert plan['cases']==(short if phase=='fresh' else long)
            for i,key in enumerate(plan['input_sha256']):
                assert key not in index and key==digest(input_payload(plan['cases'][i]['config']))
                index[key]='C29/'+phase+'/'+str(i)
        files.update(folder/f for f in ('plan.json','results.json','independent-raw-audit.json'))
    assert len(index)==4932
    save(OUT/'observed-after-validation.json',index)
    assert sha(OUT/'fresh-pairs.json')==receipt['paired_sha256']
    assert sha(OUT/'fresh-reuse.json')==receipt['reuse_sha256']
    all_keys = set()
    for group,count in [('development',1424),('fresh',292)]:
        pairs = read(OUT/(group+'-pairs.json'))
        metrics = csv_rows(OUT/(group+'-metrics.csv'))
        assert len(metrics)==len(pairs)==count
        for i,(p,m) in enumerate(zip(pairs,metrics)):
            key = p['input_sha256']
            assert key==m['input_sha256'] and key in index and key not in all_keys
            all_keys.add(key)
            assert i==p['index']==int(m['index'])
            for j,label in enumerate(('C20','C22','C29')):
                path = ROOT/p['traces'][j]
                assert path.resolve()==(OUT/m[label+'_trace']).resolve()
                row = read(path.with_name('result.json'))
                assert row['candidate_id']==(22 if p['reused'] and j==2 else int(label[1:]))
                assert row['input_sha256']==key and sha(path)==row['trace_sha256']
                assert row['nrmse']==p['nrmse'][j] and 100*row['nrmse']==float(m[label+'_pct'])
                assert row['passed']==p['passed'][j]==study.performance_pass(row)
                assert row['input_variation_rate']==p['variation'][j]
        if group=='fresh':
            for j,label in enumerate(('C20','C22','C29')):
                failures=[p['index'] for p in pairs if not p['passed'][j]]
                assert failures==receipt['failed_indices'][label]
            ok=all(p['passed'][2] for p in pairs) and all(map(long_pass,records['long']))
            assert ok==receipt['finite_study_passed']
    failed = [r['trace_file'] for phase,vals in records.items() for r in vals
              if not (long_pass(r) if phase=='long' else r['passed'])]
    assert failed==[row['trace'] for row in csv_rows(OUT/'all-failures.csv')]
    for item in read(OUT/'reproduction.json')['replays']:
        for file,h in item['sha256'].items():
            assert sha(ROOT/item['replay']/file)==h==sha(OLD/f"fresh/preview-c22-{item['old_index']}"/file)
    for file in ('trace.csv','observer.csv'):
        assert sha(OUT/'replay-268'/file)==sha(OUT/'challenge/preview-c29-060'/file)
    assert read(OUT/'replay-268/run.json')['nrmse']==receipt['groups']['all']['C29']['worst_nrmse']
    browser = read(OUT/'browser-check.json')
    assert browser['passed'] and browser['replays']>=7
    report = (OUT/'report.html').read_text(encoding='utf-8')
    payload = json.JSONDecoder().raw_decode(report.split('const db=',1)[1])[0]
    assert payload['receipt']==receipt and payload['groups']==read(OUT/'grouped-metrics.json')
    assert len(payload['replays'])==browser['replays'] and len(payload['failures'])==len(failed)
    assert len(payload['dev'])==1424 and len(payload['fresh'])==292
    pngs = list((ROOT/'docs/design').glob('preview-repair-06-*.png'))
    assert len(pngs)>=12
    for png in pngs:
        svg=png.with_suffix('.svg')
        assert ET.parse(svg).getroot().tag.endswith('svg')
        with Image.open(png) as img:
            assert img.width>900 and img.height>500
            img.verify()
        files.update((png,svg))
    doc=ROOT/'docs/PREVIEW_REPAIR_06_RESULTS.md'
    for link in re.findall(r'\]\(([^)]+)\)',doc.read_text(encoding='utf8')):
        if link.endswith('/delivery-checks.json'):
            continue
        assert (doc.parent/link).is_file(),link
    files.update([doc,FILE,FROZEN/'research-replay-only.json',FROZEN/'validation-receipt.json',
                  ROOT/'scripts/preview_release_report.js',ROOT/'scripts/preview_release_report.html',
                  ROOT/'scripts/report_preview_release.py',ROOT/'scripts/diagnose_preview_release.py',
                  ROOT/'scripts/check_preview_release_report.cjs',Path(__file__)])
    files.update(p for p in OUT.iterdir() if p.is_file() and p.name!='delivery-checks.json')
    data = dict(checks_passed=True,performance_passed=receipt['finite_study_passed'],
                frozen_selection_sha256=sha(FILE),short_pairs=len(all_keys),observed_after=len(index),
                rerun_records=sum(len(v) for v in records.values()),failed_runs=len(failed),
                chart_pairs=len(pngs),replay_268_byte_identical=True,browser=browser,
                max_tightened_gap_bound=max(gap_bounds))
    atomic_json(OUT/'delivery-checks.json',dict(data,sha256={p.relative_to(ROOT).as_posix():sha(p)
                for p in sorted(files)}))
    print(data)


if __name__=='__main__':
    main()
