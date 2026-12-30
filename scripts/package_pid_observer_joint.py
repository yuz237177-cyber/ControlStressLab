"""Save both joint-study rounds, failed candidates, validation and all figures."""
from concurrent.futures import ThreadPoolExecutor
import hashlib,json,shutil,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
FIRST=ROOT/'outputs/pid-observer-joint-2026-11-02';FOLLOW=ROOT/'outputs/pid-observer-reference-2026-11-02';REVIEW=ROOT/'outputs/pid-observer-joint-review'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    target=ROOT/'dist/ControlStressLab-pid-observer-joint-evidence-2026-11-02.zip'
    if target.exists():raise FileExistsError(target)
    summary=read(REVIEW/'summary.json')
    assert read(FIRST/'selection-audit.json')['passed'] and read(FOLLOW/'selection-audit.json')['passed']
    for folder in (FIRST/'joint_observer_pid',FOLLOW/'joint_reference_followup'):assert read(folder/'independent-audit.json')['passed']
    if summary['approved']:assert read(FOLLOW/'gui-check/acceptance.json')['passed']
    skills=[]
    for name in ('control-stability-research','experimental-design'):
        origin=Path.home()/'.codex/skills'/name;dest=REVIEW/'skills-used'/name
        shutil.copytree(origin,dest,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        skills.append(dict(name=name,source=str(origin),sha256=sha(origin/'SKILL.md')))
    (REVIEW/'skills-used.json').write_text(json.dumps(skills,ensure_ascii=False,indent=2),encoding='utf-8')
    files=set()
    for path in (FIRST,FOLLOW,REVIEW,ROOT/'src/controlstresslab',ROOT/'tests',ROOT/'scripts',ROOT/'skills/control-stability-research'):
        files.update(p for p in path.rglob('*') if p.is_file() and '__pycache__' not in p.parts)
    for name in ('docs/PID_OBSERVER_JOINT_PROTOCOL.md','docs/PID_OBSERVER_REFERENCE_PROTOCOL.md','docs/PID_OBSERVER_JOINT_RESULTS.md',
                 'docs/V1_1_ACCURACY_STABILITY_GOALS.md','docs/ROADMAP.md','README.md','CHANGELOG.md','LICENSE','pyproject.toml',
                 'configs/active-second-order-observer.json','configs/experiment-second-order-observer.json',
                 'outputs/pulse-compensation-2026-11-02/plan.json','outputs/compensation-followup-2026-11-02/plan.json','run_gui.py'):
        files.add(ROOT/name)
    for name in ('configs/active-second-order-joint.json','configs/experiment-second-order-joint.json','Start-SecondOrder-Joint.cmd'):
        if (ROOT/name).exists():files.add(ROOT/name)
    files.update((ROOT/'docs/design').glob('pid-observer-joint-*'));files=sorted(files)
    def fingerprint(p):return p.relative_to(ROOT).as_posix(),sha(p)
    with ThreadPoolExecutor(max_workers=8) as pool:hashes=dict(pool.map(fingerprint,files))
    with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in files:z.write(p,p.relative_to(ROOT).as_posix())
        z.writestr('EVIDENCE-MANIFEST.json',json.dumps(dict(files=hashes,new_research_runs=summary['new_research_runs'],
            scope='Both predeclared joint studies, original failures, raw inputs and trajectories; source delivery, not a standalone desktop release'),indent=2))
    with zipfile.ZipFile(target) as z:
        assert len(z.namelist())==len(hashes)+1
        for name,h in hashes.items():assert hashlib.sha256(z.read(name)).hexdigest()==h,name
    receipt=dict(path=str(target),bytes=target.stat().st_size,files=len(hashes)+1,sha256=sha(target),member_hashes_verified=True,
                 new_research_runs=summary['new_research_runs'],figure_pairs=summary['figure_pairs'],approved=summary['approved'])
    target.with_suffix('.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(receipt,ensure_ascii=False))
if __name__=='__main__':main()
