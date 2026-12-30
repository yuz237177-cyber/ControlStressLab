"""Archive raw failures, corrected replay, diagnostics and reproducible source."""
from concurrent.futures import ThreadPoolExecutor
import hashlib,json,shutil,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs/filtered-predictor-2026-11-02'
VELOCITY=ROOT/'outputs/predictor-velocity-review-2026-11-02'
SOURCE=ROOT/'outputs/pid-observer-reference-2026-11-02/joint_reference_followup/validation'

def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    target=ROOT/'dist/ControlStressLab-filtered-predictor-evidence-2026-11-02.zip'
    if target.exists():raise FileExistsError(target)
    summary=read(OUT/'summary.json')
    for name in ('selection-recovery-audit.json','counterexample-audit.json','recovery-receipt.json','filtered_smith_dob/independent-audit.json'):
        assert read(OUT/name)['passed']
    assert read(OUT/'data-incident.json')['invalid_for_performance_acceptance']
    skills=[]
    for name in ('control-stability-research','experimental-design'):
        origin=Path.home()/'.codex/skills'/name;dest=OUT/'skills-used'/name
        shutil.copytree(origin,dest,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        skills.append(dict(name=name,source=str(origin),sha256=sha(origin/'SKILL.md')))
    (OUT/'skills-used.json').write_text(json.dumps(skills,ensure_ascii=False,indent=2),encoding='utf-8')
    files=set()
    for path in (OUT,VELOCITY,SOURCE,ROOT/'src/controlstresslab',ROOT/'tests',ROOT/'scripts',ROOT/'skills/control-stability-research',ROOT/'configs',ROOT/'examples',ROOT/'data'):
        files.update(p for p in path.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc')
    for name in ('docs/FILTERED_PREDICTOR_PROTOCOL.md','docs/FILTERED_PREDICTOR_RESULTS.md','docs/PID_OBSERVER_JOINT_RESULTS.md',
        'docs/V1_1_ACCURACY_STABILITY_GOALS.md','docs/ROADMAP.md','README.md','CHANGELOG.md','LICENSE','pyproject.toml','run_gui.py',
        'configs/active-second-order-joint.json','configs/experiment-second-order-joint.json','Start-SecondOrder-Joint.cmd',
        'outputs/pid-observer-reference-2026-11-02/plan.json'):
        files.add(ROOT/name)
    files.update((ROOT/'docs/design').glob('filtered-predictor-*'));files=sorted(files)
    with ThreadPoolExecutor(max_workers=8) as pool:
        hashes=dict(pool.map(lambda p:(p.relative_to(ROOT).as_posix(),sha(p)),files))
    with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in files:z.write(p,p.relative_to(ROOT).as_posix())
        z.writestr('EVIDENCE-MANIFEST.json',json.dumps(dict(files=hashes,total_closed_loop_executions=800,
            corrected_auditable_runs=400,invalid_retained_runs=400,offline_saved_trace_replays=160,
            scope='Optional research branch, negative stability results, invalid original batch and independently verified replay; source delivery, not a standalone desktop release'),indent=2))
    with zipfile.ZipFile(target) as z:
        assert len(z.namelist())==len(hashes)+1
        for name,h in hashes.items():assert hashlib.sha256(z.read(name)).hexdigest()==h,name
    receipt=dict(path=str(target),bytes=target.stat().st_size,files=len(hashes)+1,sha256=sha(target),member_hashes_verified=True,
        total_closed_loop_executions=800,corrected_auditable_runs=400,figure_pairs=summary['figure_pairs'],baseline_replaced=False)
    target.with_suffix('.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(receipt,ensure_ascii=False))

if __name__=='__main__':main()
