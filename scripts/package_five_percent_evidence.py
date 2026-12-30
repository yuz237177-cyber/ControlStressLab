"""Archive all checkpoint research, failed results, data provenance and review assets."""
from concurrent.futures import ThreadPoolExecutor
import hashlib, json, shutil, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'outputs/five-percent-research-2026-11-03'
PREFIXES = ('five-percent-research', 'five-percent-feasibility', 'preview-information-bound',
            'preview-oracle', 'preview-reserve-oracle', 'causal-envelope', 'preview-reserve-policy',
            'preview-planning-audit', 'preview-mpc-pilot', 'preview-mpc-solver', 'preview-pulse-pilot',
            'preview-pulse-action', 'preview-reserve-pilot', 'preview-end-scenario',
            'preview-capability-diagnosis')

def read(p): return json.loads(p.read_text(encoding='utf-8'))
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def eligible(p): return p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc'

def main():
    target = ROOT / 'dist/ControlStressLab-five-percent-research-evidence-2026-11-03.zip'
    if target.exists(): raise FileExistsError(target)
    checks = read(OUT / 'delivery-checks.json'); assert checks['passed']
    summary = read(OUT / 'summary.json'); assert not summary['current_task_passed']
    assert (OUT / 'runtime-versions.json').is_file()
    skills = []
    for name in ('control-stability-research', 'experimental-design'):
        origin = Path.home() / '.codex/skills' / name
        dest = OUT / 'skills-used' / name
        shutil.copytree(origin, dest, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        skills.append(dict(name=name, source=str(origin), sha256=sha(origin / 'SKILL.md')))
    (OUT / 'skills-used.json').write_text(json.dumps(skills, ensure_ascii=False, indent=2), encoding='utf-8')
    files = set()
    for prefix in PREFIXES:
        folder = ROOT / f'outputs/{prefix}-2026-11-03'
        assert folder.is_dir(), folder
        files.update(p for p in folder.rglob('*') if eligible(p))
    # Keep the actual legacy raw inputs/CSVs used by re-scoring and paired bounds.
    legacy = ROOT / 'outputs/nominal-feedback-2026-11-03/nominal_feedback/validation'
    for folder in (legacy, ROOT / 'src/controlstresslab', ROOT / 'scripts', ROOT / 'tests', ROOT / 'configs',
                   ROOT / 'skills/control-stability-research', ROOT / 'docs/research',
                   ROOT / 'outputs/filtered-predictor-2026-11-02/filtered_smith_dob/development-recovered/source'):
        files.update(p for p in folder.rglob('*') if eligible(p))
    docs = ('FIVE_PERCENT_TARGET.json', 'FIVE_PERCENT_RESEARCH_RESULTS.md', 'FIVE_PERCENT_FEASIBILITY_PROTOCOL.md',
        'PREVIEW_INFORMATION_BOUND_PROTOCOL.md', 'PREVIEW_ORACLE_PROTOCOL.md', 'CAUSAL_ENVELOPE_PROTOCOL.md',
        'PREVIEW_MPC_PILOT_PROTOCOL.md', 'PREVIEW_MPC_SOLVER_PROTOCOL.md', 'PREVIEW_PULSE_PROTOCOL.md',
        'PREVIEW_PULSE_ACTION_PROTOCOL.md', 'PREVIEW_RESERVE_POLICY_PROTOCOL.md', 'PREVIEW_END_SCENARIO_PROTOCOL.md',
        'PREVIEW_CAPABILITY_DIAGNOSIS_PROTOCOL.md', 'V1_1_ACCURACY_STABILITY_GOALS.md', 'ROADMAP.md',
        'NOMINAL_FEEDBACK_RESULTS.md', 'NOMINAL_FEEDBACK_PROTOCOL.md')
    files.update(ROOT / 'docs' / name for name in docs)
    files.update((ROOT / 'docs/design').glob('five-percent-*'))
    for name in ('README.md', 'CHANGELOG.md', 'LICENSE', 'pyproject.toml', 'run_gui.py',
        'Start-SecondOrder-Nominal.cmd', 'Start-SecondOrder-Joint.cmd',
        'outputs/preview-research-checks-2026-11-03.log', 'outputs/preview-research-checks-r2-2026-11-03.log',
        'outputs/filtered-predictor-2026-11-02/full-tests.log',
        'outputs/nominal-feedback-2026-11-03/nominal_feedback/decision.json',
        'outputs/nominal-feedback-2026-11-03/delivery-checks.json'):
        files.add(ROOT / name)
    files = sorted(files); assert all(p.is_file() for p in files)
    with ThreadPoolExecutor(max_workers=8) as pool:
        hashes = dict(pool.map(lambda p:(p.relative_to(ROOT).as_posix(), sha(p)), files))
    manifest = dict(files=hashes, research_executions=386, full_saved_research_traces=385,
        initial_smoke_summary_only=1, counterfactual_executions=48, historical_rescore_inputs=160,
        current_task_achieved=False, current_task_maximum_delay=.2, input_limit=5., new_validation_started=False,
        research_checks_passed=3, prior_full_product_tests_rerun=False, product_changed=False,
        scope='Research checkpoint and negative results; not a qualified controller, product release or stability proof')
    with zipfile.ZipFile(target, 'x', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in files: z.write(p, p.relative_to(ROOT).as_posix())
        z.writestr('EVIDENCE-MANIFEST.json', json.dumps(manifest, ensure_ascii=False, indent=2))
    with zipfile.ZipFile(target) as z:
        assert len(z.namelist()) == len(hashes)+1
        assert len(set(z.namelist())) == len(z.namelist())
        for name, digest in hashes.items(): assert hashlib.sha256(z.read(name)).hexdigest() == digest, name
    receipt = dict(path=str(target), bytes=target.stat().st_size, files=len(hashes)+1, sha256=sha(target),
        member_hashes_verified=True, current_task_achieved=False, research_executions=386,
        full_saved_research_traces=385, figure_pairs=12)
    target.with_suffix('.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(receipt, ensure_ascii=False))

if __name__ == '__main__': main()
