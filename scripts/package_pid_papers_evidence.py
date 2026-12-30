"""Preserve this PID study and its exact input dependencies in a verified supplement."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parents[1]


def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""):h.update(block)
    return h.hexdigest()


def main():
    output=ROOT/"dist/ControlStressLab-v1.1.2-pid-evidence.zip"
    if output.exists():raise FileExistsError("保留已有研究包")
    files={}
    def add(path):
        path=Path(path)
        if not path.is_file():raise FileNotFoundError(path)
        name=path.relative_to(ROOT).as_posix()
        if name in files:raise ValueError("duplicate archive path: "+name)
        files[name]=path
    for folder in (ROOT/"outputs/pid-papers-refinement-r1",ROOT/"outputs/pid-papers-refinement-r2",ROOT/"outputs/pid-papers-review",
                   ROOT/"outputs/v1.1-pilot-2026-11-01/second-order"):
        for path in folder.rglob("*"):
            if path.is_file():add(path)
    # Exact previously observed inputs/scores used to design these two new rounds.
    dependencies=[ROOT/"outputs/second-order-refinement-r5/search/plan.json",ROOT/"outputs/second-order-refinement-r5/search/summary.json",
                  ROOT/"outputs/second-order-pd-comparison/validation/results.json"]
    for path in dependencies:add(path)
    for path in (ROOT/"outputs/pid-literature-research-2026-11-01").iterdir():
        if path.is_file() and path.suffix in (".json",".log"):add(path)
    for path in (ROOT/"skills/control-stability-research").rglob("*"):
        if path.is_file() and "__pycache__" not in path.parts:add(path)
    for path in (ROOT/"src/controlstresslab").rglob("*"):
        if path.is_file() and "__pycache__" not in path.parts:add(path)
    for folder,pattern in (("scripts","*.py"),("tests","test_*.py"),("configs","*.json")):
        for path in (ROOT/folder).glob(pattern):add(path)
    for pattern in ("PID_PAPERS*.md",):
        for path in (ROOT/"docs").glob(pattern):add(path)
    for pattern in ("pid-papers-*","v1.1.2-*.png"):
        for path in (ROOT/"docs/design").glob(pattern):add(path)
    for name in ("README.md","CHANGELOG.md","pyproject.toml","LICENSE","run_gui.py","ControlStressLab.spec","Start-ControlStressLab.cmd","Start-SecondOrder-PID.cmd"):
        add(ROOT/name)
    add(ROOT/"docs/PORTABLE_GUIDE.html")
    build=ROOT/"outputs/desktop-build-1.1.2"
    for name in ("desktop-acceptance.json","layout-1.5.json","layout-2.0.json"):add(build/name)
    for path in build.glob("*.png"):add(path)
    native=json.loads((build/"desktop-acceptance.json").read_text(encoding="utf8"))
    for name in ("active_papers","papers_replay","papers_frequency"):
        folder=Path(native["folders"]["relocated_project"])/"results"/Path(native["folders"][name]).name
        for path in folder.rglob("*"):
            if path.is_file():add(path)
    add(ROOT/"dist/ControlStressLab-v1.1.2-delivery.json")
    add(ROOT/"dist/v1.1.2/ControlStressLab/build-info.json")
    prior=json.loads((ROOT/"dist/ControlStressLab-stability-evidence-2026-11-01.json").read_text(encoding="utf8"))
    dependency_receipt=dict(provided_input_files={p.relative_to(ROOT).as_posix():sha(p) for p in dependencies},
        prior_full_history_archive=Path(prior["archive"]).name,prior_full_history_sha256=prior["sha256"],
        policy="This supplement includes inputs needed to rerun/audit this study. Full earlier search histories remain in the prior archive, not duplicated here.")
    entries=sorted(files.items())
    with ThreadPoolExecutor(max_workers=8) as pool:
        hashes=list(pool.map(lambda entry:sha(entry[1]),entries))
    checks=dict(zip((name for name,path in entries),hashes))
    print("Writing",len(entries),"evidence files",flush=True)
    with zipfile.ZipFile(output,"x",zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
        for name,path in entries:archive.write(path,name)
        archive.writestr("evidence-checksums.json",json.dumps(checks,indent=2))
        archive.writestr("input-dependencies.json",json.dumps(dependency_receipt,indent=2))
    # Reading each member verifies CRC as well as the independently stored SHA.
    with zipfile.ZipFile(output) as archive:
        assert json.loads(archive.read("evidence-checksums.json"))==checks
        assert json.loads(archive.read("input-dependencies.json"))==dependency_receipt
        for name,h in checks.items():assert hashlib.sha256(archive.read(name)).hexdigest()==h,name
    receipt=dict(archive=str(output),bytes=output.stat().st_size,files=len(entries)+2,sha256=sha(output),
        new_research_closed_loop_runs=3852,prior_input_dependencies_included=True,previous_history_archive_not_duplicated=True,
        figure_pairs=29,skill_files=12,desktop_delivery_receipt="ControlStressLab-v1.1.2-delivery.json",github_published=False)
    output.with_suffix(".json").write_text(json.dumps(receipt,indent=2),encoding="utf8")
    output.with_suffix(".sha256.txt").write_text(receipt["sha256"]+"  "+output.name+"\n",encoding="utf8")
    print(json.dumps(receipt),flush=True)


if __name__=="__main__":main()
