"""Create a new, integrity-checked v1.1 research evidence ZIP without touching raw results."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pilot",type=Path,default=ROOT/"outputs/v1.1-pilot-2026-11-01")
    p.add_argument("--desktop",type=Path,default=ROOT/"outputs/desktop-build-1.1.0")
    p.add_argument("--output",type=Path,default=ROOT/"dist/ControlStressLab-v1.1.0-evidence.zip")
    args=p.parse_args();output=args.output.resolve()
    if output.exists():raise FileExistsError("不覆盖现有资料包："+str(output))
    files={}
    def add(path,name):
        path=Path(path)
        if not path.is_file():raise FileNotFoundError(path)
        if name in files:raise ValueError("重复归档路径："+name)
        files[name]=path
    for path in args.pilot.rglob("*"):
        if path.is_file():add(path,"pilot/"+path.relative_to(args.pilot).as_posix())
    for name in ("first-order","second-order","fourth-order"):
        for suffix in ("pid-audit","scipy"):add(ROOT/("outputs/v1.1-"+name+"-"+suffix+".json"),"audit/"+name+"-"+suffix+".json")
    for name in ("v1.1-tests.log","v1.1-installed-audit.json"):add(ROOT/"outputs"/name,"audit/"+name)
    for path in args.desktop.glob("*.png"):add(path,"desktop/"+path.name)
    for name in ("desktop-acceptance.json","layout-1.5.json","layout-2.0.json"):add(args.desktop/name,"desktop/"+name)
    for path in (ROOT/"docs").glob("V1_1_*.md"):add(path,"docs/"+path.name)
    for path in (ROOT/"docs/design").glob("v1.1-*"):add(path,"docs/design/"+path.name)
    for path in (ROOT/"docs/research").glob("v1.1-*"):add(path,"docs/research/"+path.name)
    for path in (ROOT/"configs").glob("active-*.json"):add(path,"configs/"+path.name)
    for path in (ROOT/"src/controlstresslab").glob("*.py"):add(path,"source/controlstresslab/"+path.name)
    for name in ("check_active_evidence.py","check_tuning_evidence.py","check_coverage_reference.py","check_linear_model_reference.py","run_active_pilot.py","package_active_evidence.py","build_desktop.py"):
        add(ROOT/"scripts"/name,"source/scripts/"+name)
    for name in ("README.md","CHANGELOG.md","pyproject.toml","ControlStressLab.spec"):add(ROOT/name,name)
    add(ROOT/"dist/ControlStressLab-v1.1.0-delivery.json","desktop/delivery.json")
    hashes={name:sha(path) for name,path in sorted(files.items())}
    output.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(output,"x",zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for name,path in sorted(files.items()):z.write(path,name)
        z.writestr("evidence-checksums.json",json.dumps(hashes,indent=2))
    with zipfile.ZipFile(output) as z:
        if z.testzip():raise ValueError("ZIP损坏")
        for name,h in hashes.items():
            if hashlib.sha256(z.read(name)).hexdigest()!=h:raise ValueError("校验不一致："+name)
    receipt=dict(version="1.1.0",archive=str(output),bytes=output.stat().st_size,sha256=sha(output),files=len(files)+1)
    output.with_suffix(".json").write_text(json.dumps(receipt,indent=2),encoding="utf8")
    output.with_suffix(".sha256.txt").write_text(receipt["sha256"]+"  "+output.name+"\n",encoding="utf8")
    print(json.dumps(receipt))
