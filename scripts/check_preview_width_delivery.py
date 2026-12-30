"""Verify raw manifests, provenance, unaffected prefixes, reports and numerical gates."""
import json
import re
import sys
import unittest
from pathlib import Path

from advance_preview_width_window import (DEV,OUT,FROZEN,FILE,ROOT,checked,sha,read,checked_phase,
                                          long_pass,fresh_design,verify,summary,combine,save)
from diagnose_preview_width_window import csv_rows,DESIGN
from report_preview_width_window import grouped,records,audits

def pairs(stage,cases,runs):
    proof=read(OUT/(stage+'-reuse.json'))
    by_key={r['input_sha256']:r for r in runs}
    for record in proof['entries']:
        source=ROOT/record['source']
        key=record['input_sha256']
        if record['rerun']:
            rr=by_key[key]
            other=OUT/record['rerun']
            assert rr['trace_file']==record['rerun']
            if record['anchor'] is None:
                assert sha(other)==sha(source)
            else:
                assert record['prefix_actions']==record['anchor']+20
                with source.open('rb') as x,other.open('rb') as y:
                    for _ in range(record['prefix_actions']+1):
                        assert x.readline()==y.readline()
        else:
            assert key not in by_key and record['anchor'] is None
    a,b,p=combine(stage,runs)
    assert p==read(OUT/('fresh-pairs.json' if stage=='fresh' else 'development-pairs.json'))
    assert len(p)==cases==len(set(r['input_sha256'] for r in p))
    return a,b,p


def replay(i,pair):
    folder=OUT/f'replay-{i}'
    path=ROOT/pair['traces'][1]
    a=read(folder/'run.json')
    assert a['frozen_selection_sha256']==sha(FILE)
    assert a['input_sha256']==pair['input_sha256'] and a['nrmse']==pair['nrmse'][1]
    assert a['trace_sha256']==sha(folder/'trace.csv')==sha(path)
    assert sha(folder/'input.json')==sha(path.with_name('input.json'))
    rows,orig=csv_rows(folder/'observer.csv'),csv_rows(path.with_name('observer.csv'))
    assert len(rows)==len(orig)==600 and all(s.items()<=v.items() for s,v in zip(orig,rows))
    if pair['reused']:
        assert all(r['width_window_active']=='False' and not r['width_anchor_before'] for r in rows)
    else:
        assert sha(folder/'observer.csv')==sha(path.with_name('observer.csv'))
    return dict(index=i,trace_sha256=sha(path),common_observer_columns=len(orig[0]),
                added_observer_columns=sorted(set(rows[0])-set(orig[0])))


def run():
    assert __debug__
    suite=unittest.defaultTestLoader.loadTestsFromNames(['test_preview_width_window','test_preview_release',
                                'test_preview_onset_reserve','test_preview_repair','test_preview_research'])
    tests=unittest.TextTestRunner().run(suite)
    assert tests.wasSuccessful() and tests.testsRun==32
    frozen=checked()
    assert sha(FILE)=='c66a2247ef32d7f469283b1aa3ead3cdbe80174320308f182b6a07604f87fb99'
    proof=read(FROZEN/'validation-receipt.json')
    assert proof['frozen_selection_sha256']==sha(FILE)
    assert read(FROZEN/'research-replay-only.json')['evidence']['validation_receipt_sha256']==sha(FROZEN/'validation-receipt.json')
    for phase in DEV:
        _,runs=checked_phase(OUT,phase)
    before,after,dev=pairs('regression',1716,runs)
    assert summary(before)==frozen['baseline'] and summary(after).items()<=frozen['chosen'].items()
    short,long=fresh_design()
    base=verify('fresh',short,[29])
    ids=read(OUT/'challenge/plan.json')['original_indices']
    actual=verify('challenge',[short[i] for i in ids],[34])
    recovery=verify('long',long,[34])
    a,b,ps=pairs('fresh',324,actual)
    assert a==sorted(base,key=lambda v:v['case_index'])
    for label,rs in [('C29',a),('C34',b)]:
        assert summary(rs)==proof['groups']['all'][label]
        assert [i for i,r in enumerate(rs) if not r['passed']]==proof['failed_indices'][label]
    assert all(map(long_pass,recovery)) and proof['long_recovery_passes']==12
    assert proof['worst_tail_error']==max(r['tail_max_error'] for r in recovery)
    assert proof['finite_study_passed']==(all(r['passed'] for r in b) and all(map(long_pass,recovery)))
    for name,value in proof['audit_sha256'].items():
        assert value==sha(OUT/name/'independent-raw-audit.json')
    assert len(set(p['input_sha256'] for p in dev+ps))==2040
    assert len(read(OUT/'observed-after-validation.json'))==5268
    for stage in ('fresh','challenge','long'):
        assert frozen['created']<read(OUT/stage/'plan.json')['created']
    assert set(read(OUT/'observed-after-validation.json'))==(set(read(FROZEN/'observed-input-index.json'))|
        set(r['input_sha256'] for r in a+recovery))
    replays=[replay(i,ps[i]) for i in (268,275)]
    for r in read(OUT/'reproduction.json'):
        assert all(sha(ROOT/r['archived']/f)==sha(ROOT/r['replay']/f)==d for f,d in r['sha256'].items())
    browser=read(OUT/'browser-check.json')
    assert browser['passed'] and browser['replays']==18 and browser['links']>4000
    groups=read(OUT/'grouped-metrics.json')
    for stage in ('development','fresh'):
        text=csv_rows(OUT/(stage+'-metrics.csv'))
        rows=[]
        for d in text:
            row={}
            for name,value in d.items():
                if name in ('stage','family','input_sha256') or name.endswith('_trace'):
                    row[name]=value
                elif value in ('False','True'):
                    row[name]=value=='True'
                else:
                    row[name]=float(value) if value else None
            rows.append(row)
        assert grouped(rows)==groups[stage]
    assert len(csv_rows(OUT/'regressions.csv'))==sum(d['all']['regressed'] for d in groups.values())
    totals=audits()
    assert totals['records']==len(csv_rows(OUT/'all-runs.csv'))==790
    fails=csv_rows(OUT/'all-failures.csv')
    assert [r for r in csv_rows(OUT/'all-runs.csv') if r['passed']=='False']==fails
    for r in fails:
        path=OUT/r['trace']
        assert sha(path)==read(path.with_name('result.json'))['trace_sha256']
    assert {int(r['index']) for r in csv_rows(OUT/'history-bounds.csv') if r['first_excluded_s']}==set(proof['failed_indices']['C34'])
    figures=sorted(DESIGN.glob('preview-repair-07-*.png'))
    assert len(figures)==13 and all(f.with_suffix('.svg').stat().st_size>1000 for f in figures)
    files=figures+[f.with_suffix('.svg') for f in figures]
    files+=list(OUT.glob('*.csv'))+list(OUT.glob('*.json'))+list(OUT.glob('*.html'))+list(OUT.glob('*.png'))
    files+=list(FROZEN.glob('*.json'))+[p for p in OUT.glob('replay-*/*') if p.is_file()]
    files+=[OUT/s/f for s in (*DEV,'fresh','challenge','long') for f in
            ('plan.json','results.json','summary.json','independent-raw-audit.json')]
    files+=[p for p in (ROOT/'scripts').glob('*preview_width*') if p.is_file()]
    target=OUT/'delivery-checks.json'
    for file in ['docs/PREVIEW_REPAIR_07_PROTOCOL.md','docs/PREVIEW_REPAIR_07_RESULTS.md']:
        p=ROOT/file
        assert p.exists()
        for dest in re.findall(r'\]\(([^)]+)\)',p.read_text(encoding='utf-8')):
            path=(p.parent/dest.split('#')[0]).resolve()
            assert path==target or path.exists(),dest
        files.append(p)
    hashes={p.relative_to(ROOT).as_posix():sha(p) for p in sorted(set(files)-{target})}
    result=dict(checks_passed=True,performance_passed=proof['finite_study_passed'],frozen_selection_sha256=sha(FILE),
                frozen_dependencies=len(frozen['source_sha256']),tests=tests.testsRun,
                regression_pairs=len(dev),fresh_pairs=len(ps),unique_short=2040,observed_after=5268,
                runs=totals['records'],failed_runs=len(fails),failed_indices=proof['failed_indices'],
                long_passes=sum(map(long_pass,recovery)),chart_pairs=len(figures),replays=replays,
                browser=browser,sha256=hashes)
    save(target,result)
    assert read(target)==result
    print({k:v for k,v in result.items() if k not in ('sha256','replays')},len(hashes),'artifacts')


if __name__=='__main__':
    run()
