"""Cross-check the research checkpoint, original evidence, and product preservation."""
import ast, hashlib, json, math, re, zipfile
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'outputs/five-percent-research-2026-11-03'
PREFIXES = ('preview-mpc-pilot', 'preview-mpc-solver', 'preview-pulse-pilot',
            'preview-pulse-action', 'preview-reserve-pilot', 'preview-end-scenario',
            'preview-capability-diagnosis')

def read(p): return json.loads(p.read_text(encoding='utf-8'))
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()

class Links(HTMLParser):
    def __init__(self): super().__init__(); self.items = []
    def handle_starttag(self, tag, attrs):
        self.items.extend(v for k, v in attrs if k in ('href', 'src'))

def main():
    target = OUT / 'delivery-checks.json'
    if target.exists(): raise FileExistsError(target)
    summary = read(OUT / 'summary.json')
    goal = read(ROOT / 'docs/FIVE_PERCENT_TARGET.json')
    assert goal['maximum_measurement_delay_s'] == .2 and goal['input_limit_N'] == 5.
    assert goal['status'] == 'research_not_yet_achieved'
    assert not summary['current_task_passed'] and not summary['new_validation_started']
    assert not summary['source_integrated'] and not summary['product_source_changed']
    assert summary['total_research_executions'] == 386 and summary['saved_full_trajectories'] == 385
    assert summary['primary_formal_runs'] == 336 and summary['counterfactual_runs'] == 48
    traces = []; prefixes = 0; max_physical = 0.
    for prefix in PREFIXES:
        folder = ROOT / f'outputs/{prefix}-2026-11-03'
        audit = read(folder / 'independent-raw-audit.json')
        assert audit['passed']
        for name, digest in audit['raw_sha256'].items():
            assert sha(folder / name) == digest, (folder.name, name)
        paths = [p / 'trace.csv' for p in folder.iterdir()
                 if p.is_dir() and (p / 'result.json').exists()]
        assert len(paths) == audit['records']
        traces.extend(paths); prefixes += audit['causal_prefix_pairs']
        max_physical = max(max_physical, audit['max_physical_replay_error'])
    assert len(traces) == len(set(traces)) == 385 and prefixes == 376
    assert all(p.is_file() for p in traces)
    parser = Links(); parser.feed((OUT / 'report.html').read_text(encoding='utf-8'))
    assert all((OUT / item).is_file() for item in parser.items)
    assert sum(item.endswith('/trace.csv') for item in parser.items) == 385
    doc = ROOT / 'docs/FIVE_PERCENT_RESEARCH_RESULTS.md'
    links = re.findall(r'\]\(([^)]+)\)', doc.read_text(encoding='utf-8'))
    missing = [x for x in links if not x.startswith('http') and
               not x.startswith('../dist/') and (doc.parent / x).resolve() != target.resolve()
               and not (doc.parent / x).is_file()]
    assert not missing, missing
    for name in summary['figures']:
        for ext in ('png', 'svg'):
            p = OUT / f'figures/{name}.{ext}'
            assert p.stat().st_size > 1000
            assert sha(p) == sha(ROOT / f'docs/design/five-percent-research-{name}.{ext}')
    snapshot = ROOT / 'outputs/filtered-predictor-2026-11-02/filtered_smith_dob/development-recovered/source'
    product = list((ROOT / 'src/controlstresslab').glob('*.py'))
    assert len(product) == 61 and all(sha(p) == sha(snapshot / p.name) for p in product)
    previous = ROOT / 'dist/ControlStressLab-nominal-feedback-evidence-2026-11-03.zip'
    assert sha(previous) == '598e4a586e9f960912ba2b31f4c460e19f6f34764893103f4cbc138e8dd95925'
    with zipfile.ZipFile(previous) as archive:
        old = json.loads(archive.read('EVIDENCE-MANIFEST.json'))['files']
    preserved = ('configs/active-second-order-nominal.json', 'configs/experiment-second-order-nominal.json',
                 'Start-SecondOrder-Nominal.cmd', 'configs/active-second-order-joint.json',
                 'configs/experiment-second-order-joint.json', 'Start-SecondOrder-Joint.cmd')
    assert all(sha(ROOT / name) == old[name] for name in preserved)
    legacy = ROOT / 'outputs/nominal-feedback-2026-11-03/nominal_feedback/validation'
    rescored = read(ROOT / 'outputs/five-percent-feasibility-2026-11-03/summary.json')['current_saved_cases']
    assert len(rescored) == 160 and all((legacy / r['trace_file']).is_file() for r in rescored)
    assert read(ROOT / 'outputs/preview-planning-audit-2026-11-03/receipt.json')['passed']
    for name in ('five-percent-feasibility', 'preview-information-bound'):
        assert read(ROOT / f'outputs/{name}-2026-11-03/independent-audit.json')['passed']
    log = ROOT / 'outputs/preview-research-checks-r2-2026-11-03.log'
    text = log.read_text(encoding='utf-8-sig'); assert 'Ran 3 tests' in text and '\nOK' in text
    scripts = list((ROOT / 'scripts').glob('*preview*.py')) + [Path(__file__),
        ROOT / 'scripts/report_five_percent_research.py', ROOT / 'scripts/package_five_percent_evidence.py']
    scripts = sorted(set(scripts))
    for p in scripts: ast.parse(p.read_text(encoding='utf-8-sig'))
    result = dict(passed=True, current_goal_achieved=False, current_goal_maximum_delay=.2,
        research_executions=386, full_saved_traces=385, independently_checked_causal_prefix_pairs=prefixes,
        max_independent_physical_replay_error=max_physical, report_local_links=len(parser.items),
        document_links=len(links), figure_pairs=12, unchanged_product_modules=len(product),
        old_presets_and_launchers_unchanged=True, prior_evidence_archive_unchanged=True,
        historical_rescore_sources=160, research_checks_passed=3, full_product_tests_rerun=False,
        syntax_scripts=len(scripts), new_validation_started=False,
        visually_reviewed=['development-phases', 'estimate-information-delay', 'capability-diagnostics',
                           'positive-short', 'planning-relaxations'],
        checked_source_sha256={p.relative_to(ROOT).as_posix():sha(p) for p in scripts})
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    assert all(x.startswith('http') or x.startswith('../dist/') or (doc.parent / x).is_file() for x in links)
    print(json.dumps({k:v for k,v in result.items() if k!='checked_source_sha256'}, ensure_ascii=False))

if __name__ == '__main__': main()
