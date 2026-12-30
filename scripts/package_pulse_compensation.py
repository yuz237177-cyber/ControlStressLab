"""Archive bounded pulse-refinement evidence without replacing an old delivery."""
from concurrent.futures import ThreadPoolExecutor
import hashlib,json,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs/pulse-compensation-2026-11-02';PHASE=OUT/'observer_fixed_pid'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    target=ROOT/'dist/ControlStressLab-pulse-compensation-evidence-2026-11-02-reviewed.zip'
    if target.exists():raise FileExistsError(target)
    assert read(PHASE/'independent-audit.json')['passed'] and read(OUT/'selection-audit.json')['passed']
    plan=read(OUT/'plan.json');assert sha(ROOT/'configs/active-second-order-observer.json')==plan['baseline_preset_sha256']
    summary=read(OUT/'summary.json');assert summary['new_research_runs']==720 and summary['outcome']=='no_replacement'
    files=set()
    for name in (OUT.relative_to(ROOT),Path('src/controlstresslab'),Path('scripts'),Path('tests'),Path('skills/control-stability-research')):
        files.update(p for p in (ROOT/name).rglob('*') if p.is_file() and '__pycache__' not in p.parts)
    for name in ('configs/active-second-order-observer.json','configs/experiment-second-order-observer.json',
                 'docs/V1_1_ACCURACY_STABILITY_GOALS.md','docs/PULSE_COMPENSATION_PROTOCOL.md','docs/PULSE_COMPENSATION_RESULTS.md',
                 'docs/OBSERVER_RESIDUAL_RESULTS.md','docs/OBSERVER_RESIDUAL_DIAGNOSIS_PROTOCOL.md','docs/ROADMAP.md',
                 'outputs/compensation-followup-2026-11-02/plan.json','outputs/observer-residual-diagnosis-2026-11-02/summary.json',
                 'outputs/observer-residual-diagnosis-2026-11-02/counterfactuals/results.json',
                 'README.md','CHANGELOG.md','LICENSE','pyproject.toml','run_gui.py','Start-SecondOrder-Observer.cmd'):
        files.add(ROOT/name)
    files.update((ROOT/'docs/design').glob('pulse-compensation-*'));files=sorted(files)
    def fingerprint(p):return p.relative_to(ROOT).as_posix(),sha(p)
    with ThreadPoolExecutor(max_workers=8) as pool:hashes=dict(pool.map(fingerprint,files))
    with zipfile.ZipFile(target,'x',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in files:z.write(p,p.relative_to(ROOT).as_posix())
        z.writestr('EVIDENCE-MANIFEST.json',json.dumps(dict(files=hashes,scope='720 new development runs, no accepted replacement; contains source training plan and observed input lineage'),indent=2))
    with zipfile.ZipFile(target) as z:
        assert len(z.namelist())==len(hashes)+1
        for name,h in hashes.items():assert hashlib.sha256(z.read(name)).hexdigest()==h,name
    receipt=dict(path=str(target),bytes=target.stat().st_size,files=len(hashes)+1,sha256=sha(target),member_hashes_verified=True,
                 new_research_runs=720,figure_pairs=summary['figure_pairs'],displayed_figure_pairs=6,outcome='no_replacement')
    target.with_suffix('.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(receipt,ensure_ascii=False))
if __name__=='__main__':main()
