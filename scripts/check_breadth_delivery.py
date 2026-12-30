"""Seal the completed development archive. Fail if any input, chart, link or prior record drifted."""
from collections import Counter
from pathlib import Path
import platform
import re
import subprocess
import sys

from measure_preview_breadth import OUT, OLD, ROOT, PREVIEW, PHASES, METHODS, rows, load, save, sha
from plot_preview_breadth import TITLES, DESIGN

DOC=ROOT/'docs/PREVIEW_BREADTH_09_RESULTS.md'


def test():
    modules=['test_preview_breadth','test_preview_evidence_guard','test_preview_width_window',
             'test_preview_release','test_preview_onset_reserve','test_preview_repair','test_preview_research']
    proc=subprocess.run([sys.executable,'-m','unittest',*modules],cwd=ROOT,capture_output=True,text=True)
    report=proc.stdout+proc.stderr
    print(report,flush=True)
    assert proc.returncode==0 and 'Ran 50 tests' in report and report.strip().endswith('OK')
    save(OUT/'test-results.json',dict(passed=True,tests=50,python=platform.python_version(),modules=modules,
        files={m+'.py':sha(ROOT/'scripts'/(m+'.py')) for m in modules}))


def verify():
    summary=load(OUT/'results-summary.json')
    prior=load(OLD/'delivery-checks.json')
    assert prior['checks_passed'] and all(sha(OLD/k)==v for k,v in prior['files'].items())
    assert load(OUT/'offline-ui-check.json')['passed']
    assert load(OUT/'test-results.json')['tests']==50
    assert not (OUT/'frozen').exists() and not (OUT/'fresh').exists()
    design=load(OUT/'design.json')
    assert all(sha(ROOT/k)==v for k,v in design['source_sha256'].items())
    checks=load(OUT/'audits.json')
    assert len(checks)==8 and sum(v['records'] for v in checks.values())==4260
    raw=0
    for stage,v in checks.items():
        file=OUT/stage/'independent-raw-audit.json'
        assert sha(file)==v['audit_hash'] and v['passed']
        manifest=load(file)['files_sha256']
        for k,h in manifest.items():
            assert sha(OUT/k)==h,k
        raw+=len(manifest)
    assert load(OUT/'residual-check.json')['source_sha256']==sha(ROOT/'scripts/diagnose_breadth_residual.py')
    # Cross-check original source paths against their full historical input hashes.
    merged=rows(OUT/'development-metrics.csv')
    for r in merged:
        for m in PREVIEW:
            path=ROOT/r[m+'_trace']
            item=load(path.with_name('result.json'))
            assert item['input_sha256']==r['input_sha256'] and item['nrmse']==float(r[m+'_nrmse'])
            assert sha(path)==item['trace_sha256']
    links=re.findall(r'\]\(([^)]+)\)',DOC.read_text(encoding='utf-8'))
    for link in links:
        assert (DOC.parent/link.split('#')[0]).is_file(),link
    data=[*rows(OUT/'short-runs.csv'),*rows(OUT/'recovery-runs.csv'),*rows(OUT/'factor-metrics.csv')]
    assert len(data)==len({r['trace'] for r in data})==4260
    assert {r['trace'] for r in data if r['passed']=='False'}=={r['trace'] for r in rows(OUT/'all-failures.csv')}
    assert all((OUT/r['trace']).is_file() for r in data)
    count=summary['paired']
    assert count['new']+count['both']+count['fixed']==len(rows(OUT/'preview-failures.csv'))
    assert count['worse']==len(rows(OUT/'preview-regressions.csv'))
    assert summary['selection']==summary['validation']==False
    assert all(summary['short'][m]['passed']<670 for m in METHODS)
    files=[p for p in OUT.iterdir() if p.is_file() and p.name!='delivery-checks.json']
    files+=list((OUT/'failure-details').glob('*.csv'))
    files+=[DESIGN/('preview-breadth-09-'+name+'.'+ext) for name in TITLES for ext in ('png','svg')]
    files+=[DOC,ROOT/'docs/PREVIEW_BREADTH_09_PROTOCOL.md']
    files+=[p for p in (ROOT/'scripts').glob('*breadth*') if p.is_file()]
    assert all(p.stat().st_size>0 for p in files)
    result=dict(checks_passed=True,performance_passed=False,development_only=True,
        frozen=False,validation_generated=False,runs=len(data),raw_manifest_entries=raw,
        independent_stages=len(checks),prior_source_files=len(design['source_sha256']),
        distinct_short=len(merged),observed=summary['archive']['observed'],
        failed_runs=sum(v['passed']=='False' for v in data),preview_failure_inputs=len(rows(OUT/'preview-failures.csv')),
        tests=50,figures=len(TITLES),documentation_links=len(links),cwd='project root',
        files={p.relative_to(ROOT).as_posix():sha(p) for p in sorted(files)})
    save(OUT/'delivery-checks.json',result)
    print({k:v for k,v in result.items() if k!='files'},flush=True)


if __name__=='__main__':
    if not __debug__:raise RuntimeError('Assertions required')
    test()
    verify()
