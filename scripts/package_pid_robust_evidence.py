"""Package new robust-PID studies with prior inputs and verify every archive member."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import zipfile

ROOT=Path(__file__).resolve().parents[1]

def main():
    target=ROOT/"dist/ControlStressLab-pid-robust-evidence-2026-11-02.zip"
    if target.exists():raise FileExistsError(target)
    files=set()
    for name in ("outputs/pid-robust-refinement-r1","outputs/pid-robust-refinement-r2","outputs/pid-robust-review",
                 "outputs/pid-papers-refinement-r2/validation","src/controlstresslab","tests","scripts","skills/control-stability-research"):
        files.update(p for p in (ROOT/name).rglob('*') if p.is_file() and '__pycache__' not in p.parts)
    for name in ("configs/active-second-order-pid-papers.json","configs/experiment-second-order-pid-papers.json",
                 "outputs/pid-papers-refinement-r2/search/plan.json","outputs/pid-papers-refinement-r1/validation/results.json",
                 "docs/PID_ROBUST_REFINEMENT_PROTOCOL.md","docs/PID_ROBUST_BALANCED_PROTOCOL.md","docs/PID_ROBUST_RESULTS.md",
                 "docs/PID_PAPERS_LONG_RECOVERY_PROTOCOL.md","docs/PID_PAPERS_RESULTS.md","pyproject.toml","LICENSE"):
        files.add(ROOT/name)
    files.update((ROOT/"docs/design").glob("pid-robust-*"))
    files=sorted(files)
    def fingerprint(p):return p.relative_to(ROOT).as_posix(),hashlib.sha256(p.read_bytes()).hexdigest()
    with ThreadPoolExecutor(max_workers=8) as pool:hashes=dict(pool.map(fingerprint,files))
    with zipfile.ZipFile(target,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
        for path in files:archive.write(path,path.relative_to(ROOT).as_posix())
        archive.writestr("EVIDENCE-MANIFEST.json",json.dumps(dict(date="2026-11-02",files=hashes,scope="new studies plus declared prior input dependencies; not a new desktop release"),ensure_ascii=False,indent=2))
    with zipfile.ZipFile(target) as archive:
        assert len(archive.namelist())==len(hashes)+1
        for name,h in hashes.items():assert hashlib.sha256(archive.read(name)).hexdigest()==h,name
    receipt=dict(path=str(target),bytes=target.stat().st_size,files=len(hashes)+1,sha256=hashlib.sha256(target.read_bytes()).hexdigest(),member_hashes_verified=True,new_research_runs=3524,figure_pairs=20,outcome="no_replacement")
    target.with_suffix('.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(json.dumps(receipt,ensure_ascii=False))

if __name__=="__main__":main()
