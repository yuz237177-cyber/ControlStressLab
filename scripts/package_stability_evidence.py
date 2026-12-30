"""Self-contained evidence archive; verify every archived file without overwriting history."""
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

ROOT=Path(__file__).resolve().parents[1]


def sha(path):
    digest=hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda:stream.read(1024*1024),b""):digest.update(block)
    return digest.hexdigest()


def main():
    archive=ROOT/"dist/ControlStressLab-stability-evidence-2026-11-01.zip"
    if archive.exists(): raise FileExistsError("保留已有证据包")
    # Preserve all automatically produced plots outside ignored output folders too.
    for label,root in (("r4",ROOT/"outputs/second-order-refinement-r4"),("pd",ROOT/"outputs/second-order-pd-comparison")):
        for section in ("search","validation","recovery","diagnostics"):
            for path in (root/section/"figures").glob("*"):
                if path.suffix not in (".png",".svg"): continue
                destination=ROOT/f"docs/design/second-order-stability-raw-{label}-{section}-{path.name}"
                if destination.exists():
                    if sha(destination)!=sha(path):raise FileExistsError(destination)
                else:shutil.copyfile(path,destination)
    files={}
    def add(path):
        path=Path(path)
        if not path.is_file(): raise FileNotFoundError(path)
        name=path.relative_to(ROOT).as_posix()
        if name in files: raise ValueError("duplicate archive path: "+name)
        files[name]=path
    folders=[ROOT/f"outputs/second-order-refinement-r{i}" for i in range(1,7)]
    folders += [ROOT/"outputs/v1.1-pilot-2026-11-01/second-order",ROOT/"outputs/second-order-pd-comparison",ROOT/"outputs/second-order-stability-review"]
    for folder in folders:
        for path in folder.rglob("*"):
            if path.is_file():add(path)
    for pattern in ("SECOND_ORDER_*.md",):
        for path in (ROOT/"docs").glob(pattern):add(path)
    for path in (ROOT/"docs/design").glob("second-order-*"):add(path)
    for path in (ROOT/"src/controlstresslab").glob("*.py"):add(path)
    for path in (ROOT/"tests").glob("test_*.py"):add(path)
    for path in (ROOT/"skills/control-stability-research").rglob("*"):
        if path.is_file() and "__pycache__" not in path.parts:add(path)
    scripts=("refine_second_order_decay.py","refine_second_order_smooth_decay.py","refine_second_order_pd.py","compare_second_order_pd.py",
        "check_decay_refinement.py","check_rejected_refinement.py","finalize_rejected_refinement.py","report_second_order_stability.py","package_stability_evidence.py",
        "check_refinement_evidence.py","check_refinement_poles.py","check_tuning_evidence.py","check_coverage_reference.py","check_frequency_reference.py",
        "refine_second_order_stable.py","refine_second_order_feedforward.py")
    for name in scripts:add(ROOT/"scripts"/name)
    for name in ("active-second-order.json","active-second-order-improved.json","experiment-second-order-improved.json","refinement-second-order.json"):add(ROOT/"configs"/name)
    for name in ("README.md","CHANGELOG.md","pyproject.toml"):add(ROOT/name)
    for name in ("stability-tests-2026-11-01.log","stability-targeted-tests-2026-11-01.log"):add(ROOT/"outputs"/name)
    checks={name:sha(path) for name,path in sorted(files.items())}
    archive.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(archive,"x",zipfile.ZIP_DEFLATED,compresslevel=6) as bundle:
        for name,path in sorted(files.items()):bundle.write(path,name)
        bundle.writestr("evidence-checksums.json",json.dumps(checks,indent=2))
    with zipfile.ZipFile(archive) as bundle:
        assert bundle.testzip() is None
        for name,h in checks.items():assert hashlib.sha256(bundle.read(name)).hexdigest()==h,name
    receipt=dict(archive=str(archive),bytes=archive.stat().st_size,files=len(files)+1,sha256=sha(archive),
        new_closed_loop_runs=5392,reused_development_runs=1056,prior_rounds_included=True,default_controller_changed=False,
        desktop_rebuilt=False,github_published=False,scope="synthetic model research evidence, not an improved desktop release")
    archive.with_suffix(".json").write_text(json.dumps(receipt,indent=2),encoding="utf8")
    archive.with_suffix(".sha256.txt").write_text(receipt["sha256"]+"  "+archive.name+"\n",encoding="utf8")
    print(json.dumps(receipt),flush=True)


if __name__ == "__main__": main()
