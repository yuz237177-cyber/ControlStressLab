"""Archive all new raw evidence and verify every member's SHA256."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import zipfile
ROOT=Path(__file__).resolve().parents[1]
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def main():
    target=ROOT/'dist/ControlStressLab-compensation-evidence-2026-11-02.zip'
    if target.exists():raise FileExistsError(target)
    assert read(ROOT/'outputs/compensation-followup-2026-11-02/pid_dob_followup/decision.json')['approved']
    assert read(ROOT/'outputs/compensation-gui-check/acceptance.json')['passed']
    assert read(ROOT/'outputs/compensation-gui-check-fonts/acceptance.json')['passed']
    files=set()
    for name in ('outputs/compensation-study-2026-11-02','outputs/compensation-followup-2026-11-02',
                 'outputs/compensation-review','outputs/compensation-gui-check','outputs/compensation-gui-check-fonts','src/controlstresslab','tests','scripts','skills/control-stability-research'):
        files.update(p for p in (ROOT/name).rglob('*') if p.is_file() and '__pycache__' not in p.parts)
    for name in ('configs/active-second-order-pid-papers.json','configs/experiment-second-order-pid-papers.json',
                 'configs/active-second-order-observer.json','configs/experiment-second-order-observer.json',
                 'outputs/pid-robust-refinement-r2/search/plan.json','outputs/pid-robust-refinement-r1/search/plan.json',
                 'outputs/pid-robust-refinement-r1/validation/results.json',
                 'docs/COMPENSATION_STUDY_PROTOCOL.md','docs/COMPENSATION_FOLLOWUP_PROTOCOL.md','docs/COMPENSATION_ABLATION_PROTOCOL.md',
                 'docs/COMPENSATION_RESULTS.md','docs/PID_ROBUST_RESULTS.md','README.md','pyproject.toml','LICENSE',
                 'Start-SecondOrder-Observer.cmd','run_gui.py'):
        files.add(ROOT/name)
    files.update((ROOT/'docs/design').glob('compensation-*'));files=sorted(files)
    def fingerprint(p):return p.relative_to(ROOT).as_posix(),hashlib.sha256(p.read_bytes()).hexdigest()
    with ThreadPoolExecutor(max_workers=8) as pool:hashes=dict(pool.map(fingerprint,files))
    with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
        for path in files:archive.write(path,path.relative_to(ROOT).as_posix())
        archive.writestr('EVIDENCE-MANIFEST.json',json.dumps(dict(date='2026-11-02',files=hashes,
            scope='7656 new research runs; source preset and GUI check; not a new portable release'),ensure_ascii=False,indent=2))
    with zipfile.ZipFile(target) as archive:
        assert len(archive.namelist())==len(hashes)+1
        for name,h in hashes.items():assert hashlib.sha256(archive.read(name)).hexdigest()==h,name
    summary=read(ROOT/'outputs/compensation-review/summary.json')
    receipt=dict(path=str(target),bytes=target.stat().st_size,files=len(hashes)+1,sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
                 member_hashes_verified=True,new_research_runs=summary['new_research_runs'],figure_pairs=len(summary['figures']),outcome=summary['outcome'])
    target.with_suffix('.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(receipt,ensure_ascii=False))
if __name__=='__main__':main()
