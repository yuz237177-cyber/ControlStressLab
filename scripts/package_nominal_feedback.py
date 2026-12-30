"""Bundle the bounded study, independent receipts and original raw evidence."""
from concurrent.futures import ThreadPoolExecutor
import hashlib,json,shutil,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'outputs/nominal-feedback-2026-11-03';DIAG=ROOT/'outputs/nominal-model-diagnosis-2026-11-03'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    target=ROOT/'dist/ControlStressLab-nominal-feedback-evidence-2026-11-03.zip'
    if target.exists():raise FileExistsError(target)
    summary=read(OUT/'summary.json');assert summary['decision']['approved']
    for p in (OUT/'selection-audit.json',OUT/'validation-summary-audit.json',OUT/'nominal_feedback/independent-audit.json',DIAG/'independent-audit.json',OUT/'frequency-check/acceptance.json',OUT/'gui-check/acceptance.json'):
        assert read(p)['passed']
    skills=[]
    for name in ('control-stability-research','experimental-design'):
        origin=Path.home()/'.codex/skills'/name;dest=OUT/'skills-used'/name
        shutil.copytree(origin,dest,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        skills.append(dict(name=name,source=str(origin),sha256=sha(origin/'SKILL.md')))
    (OUT/'skills-used.json').write_text(json.dumps(skills,ensure_ascii=False,indent=2),encoding='utf-8');files=set()
    for folder in (OUT,DIAG,ROOT/'src/controlstresslab',ROOT/'tests',ROOT/'scripts',ROOT/'skills/control-stability-research',ROOT/'configs',ROOT/'examples',ROOT/'data'):
        files.update(p for p in folder.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc')
    for name in ('README.md','CHANGELOG.md','LICENSE','pyproject.toml','run_gui.py','Start-SecondOrder-Nominal.cmd','Start-SecondOrder-Joint.cmd',
        'docs/ROADMAP.md','docs/V1_1_ACCURACY_STABILITY_GOALS.md','docs/NOMINAL_FEEDBACK_PROTOCOL.md','docs/NOMINAL_FEEDBACK_RESULTS.md',
        'docs/NOMINAL_MODEL_DIAGNOSIS_PROTOCOL.md','docs/FILTERED_PREDICTOR_RESULTS.md','docs/PID_OBSERVER_JOINT_RESULTS.md',
        'outputs/filtered-predictor-2026-11-02/plan.json','outputs/filtered-predictor-2026-11-02/full-tests.log'):
        files.add(ROOT/name)
    files.update((ROOT/'docs/design').glob('nominal-feedback-*'));files=sorted(files)
    with ThreadPoolExecutor(max_workers=8) as pool:hashes=dict(pool.map(lambda p:(p.relative_to(ROOT).as_posix(),sha(p)),files))
    with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in files:z.write(p,p.relative_to(ROOT).as_posix())
        z.writestr('EVIDENCE-MANIFEST.json',json.dumps(dict(files=hashes,research_closed_loop_runs=summary['new_closed_loop_runs'],
            intervals=summary['intervals'],diagnostic_matrices=144,prior_full_tests_rerun=False,
            scope='Bounded existing-controller co-design, frozen fresh pairs, all failed/remaining cases and source preset; integration checks separate from research budget; not a standalone desktop release'),indent=2))
    with zipfile.ZipFile(target) as z:
        assert len(z.namelist())==len(hashes)+1
        for name,h in hashes.items():assert hashlib.sha256(z.read(name)).hexdigest()==h,name
    receipt=dict(path=str(target),bytes=target.stat().st_size,files=len(hashes)+1,sha256=sha(target),member_hashes_verified=True,
        research_closed_loop_runs=summary['new_closed_loop_runs'],figure_pairs=summary['figure_pairs'],approved=True)
    target.with_suffix('.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(receipt,ensure_ascii=False))
if __name__=='__main__':main()
