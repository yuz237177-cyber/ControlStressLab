"""Package all strict-development attempts, both frozen rounds, sources and figures."""
from concurrent.futures import ThreadPoolExecutor
import hashlib,json,shutil,zipfile
from pathlib import Path
from preview_evidence_catalog import SOFTWARE_NAMES,software_ledger
ROOT=Path(__file__).resolve().parents[1];BASE=ROOT/'outputs/preview-tenth-second-2026-11-03';OUT=BASE/'report'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def eligible(p):return p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc'
def main():
    target=ROOT/'dist/ControlStressLab-preview-010-evidence-2026-11-03.zip'
    if target.exists():raise FileExistsError(target)
    summary=read(OUT/'summary.json');checks=read(OUT/'delivery-checks.json');assert summary['finite_study_passed'] and checks['passed'];software=software_ledger()
    for name in ('control-stability-research','experimental-design'):
        origin=Path.home()/'.codex/skills'/name;dest=BASE/'skills-used'/name
        shutil.copytree(origin,dest,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    files=set()
    for folder in (BASE,ROOT/'outputs/preview-fast-equivalence-2026-11-03',ROOT/'src/controlstresslab',ROOT/'scripts',
                   ROOT/'tests',ROOT/'configs',ROOT/'skills/control-stability-research'):
        files.update(p for p in folder.rglob('*') if eligible(p))
    for name in (*SOFTWARE_NAMES,'preview-tempered-software-2026-11-03'):
        files.update(p for p in (ROOT/'outputs'/name).rglob('*') if eligible(p))
    files.update((ROOT/'docs').glob('PREVIEW_TENTH*'))
    files.update((ROOT/'docs/design').glob('preview-010-*'))
    for name in ('README.md','CHANGELOG.md','LICENSE','pyproject.toml','run_gui.py','Start-SecondOrder-Nominal.cmd','Start-SecondOrder-Joint.cmd','Start-Preview-010-Research.cmd',
        'docs/ROADMAP.md','docs/V1_1_ACCURACY_STABILITY_GOALS.md','docs/FIVE_PERCENT_TARGET.json','docs/FIVE_PERCENT_TARGET_020_HISTORY.json',
        'docs/FIVE_PERCENT_RESEARCH_RESULTS.md','dist/ControlStressLab-five-percent-research-evidence-2026-11-03.zip',
        'dist/ControlStressLab-five-percent-research-evidence-2026-11-03.json'):
        files.add(ROOT/name)
    files=sorted(files);assert all(p.is_file() for p in files)
    with ThreadPoolExecutor(max_workers=8) as pool:hashes=dict(pool.map(lambda p:(p.relative_to(ROOT).as_posix(),sha(p)),files))
    manifest=dict(files=hashes,research_executions=summary['new_research_executions'],software_feedback_executions=software['feedback_executions'],software_ledger=software,
        current_task=dict(max_delay=.1,input_limit=5.,target=.05,window=[.5,12.]),finite_study_passed=True,
        development_cases=summary['development_cases'],fresh_cases=172,long_checks=12,first_two_failed_fresh_checks_preserved=True,
        unchanged_product=True,full_product_tests_rerun=False,scope=summary['scope'])
    with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for p in files:z.write(p,p.relative_to(ROOT).as_posix())
        z.writestr('EVIDENCE-MANIFEST.json',json.dumps(manifest,ensure_ascii=False,indent=2))
    with zipfile.ZipFile(target) as z:
        assert len(z.namelist())==len(hashes)+1==len(set(z.namelist()))
        for name,h in hashes.items():assert hashlib.sha256(z.read(name)).hexdigest()==h,name
    receipt=dict(path=str(target),bytes=target.stat().st_size,files=len(hashes)+1,sha256=sha(target),
        member_hashes_verified=True,finite_study_passed=True,research_executions=summary['new_research_executions'],figure_pairs=summary['figure_pairs'])
    target.with_suffix('.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(receipt,ensure_ascii=False))
if __name__=='__main__':main()
