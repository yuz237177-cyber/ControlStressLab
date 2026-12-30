"""Preserve all three refinement rounds and original evidence in a new verified ZIP."""
import hashlib
import json
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()

if __name__=="__main__":
    output=ROOT/"dist/ControlStressLab-v1.1.1-second-order-evidence.zip"
    if output.exists():raise FileExistsError(output)
    files={}
    def add(path,name=None):
        path=Path(path)
        if not path.is_file():raise FileNotFoundError(path)
        name=name or path.relative_to(ROOT).as_posix()
        if name in files:raise ValueError("duplicate archive path")
        files[name]=path
    for folder in [ROOT/f"outputs/second-order-refinement-r{i}" for i in (1,2,3)]+[ROOT/"outputs/v1.1-pilot-2026-11-01/second-order"]:
        for path in folder.rglob("*"):
            if path.is_file() and not path.name.startswith("native"):add(path)
    for path in (ROOT/"docs").glob("SECOND_ORDER_*.md"):add(path)
    for path in (ROOT/"docs/design").glob("second-order-*"):add(path)
    for path in (ROOT/"docs/research").glob("second-order-*.json"):add(path)
    for name in ("active-second-order.json","active-second-order-improved.json","experiment-second-order-improved.json","refinement-second-order.json"):add(ROOT/"configs"/name)
    for path in (ROOT/"src/controlstresslab").glob("*.py"):add(path)
    for name in ("check_refinement_evidence.py","check_refinement_poles.py","check_tuning_evidence.py","check_coverage_reference.py","check_frequency_reference.py","refine_second_order_stable.py","refine_second_order_feedforward.py","package_second_order_evidence.py"):
        add(ROOT/"scripts"/name)
    for path in (ROOT/"tests").glob("test_*forward.py"):add(path)
    add(ROOT/"tests/test_refinement.py")
    for name in ("README.md","CHANGELOG.md","pyproject.toml","Start-SecondOrder-Refined.cmd"):add(ROOT/name)
    desktop=ROOT/"outputs/desktop-build-1.1.1"
    for name in ("desktop-acceptance.json","layout-1.5.json","layout-2.0.json"):add(desktop/name)
    for path in desktop.glob("*.png"):add(path)
    add(ROOT/"dist/ControlStressLab-v1.1.1-delivery.json")
    checks={name:sha(path) for name,path in sorted(files.items())}
    output.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(output,"x",zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for name,path in sorted(files.items()):z.write(path,name)
        z.writestr("evidence-checksums.json",json.dumps(checks,indent=2))
    with zipfile.ZipFile(output) as z:
        if z.testzip():raise ValueError("invalid ZIP")
        for name,h in checks.items():
            if hashlib.sha256(z.read(name)).hexdigest()!=h:raise ValueError(name)
    receipt=dict(archive=str(output),bytes=output.stat().st_size,sha256=sha(output),files=len(files)+1)
    output.with_suffix(".json").write_text(json.dumps(receipt,indent=2),encoding="utf8")
    output.with_suffix(".sha256.txt").write_text(receipt["sha256"]+"  "+output.name+"\n",encoding="utf8")
    print(json.dumps(receipt))
