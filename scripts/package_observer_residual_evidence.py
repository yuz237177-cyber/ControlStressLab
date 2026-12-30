"""Preserve new diagnostics, exact source data and independently verified hashes."""
from concurrent.futures import ThreadPoolExecutor
import hashlib,json,shutil,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs/observer-residual-diagnosis-2026-11-02'
SOURCE=ROOT/'outputs/compensation-followup-2026-11-02/pid_dob_followup'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
def main():
    archive=ROOT/'dist/ControlStressLab-observer-residual-evidence-2026-11-02.zip'
    if archive.exists():raise FileExistsError(archive)
    audits=[OUT/name for name in ('independent-audit.json','design-audit.json','analysis-audit.json','input-distinctness.json')]
    assert all(read(p)['passed'] for p in audits)
    plan=read(OUT/'plan.json');assert sha(ROOT/'configs/active-second-order-observer.json')==plan['baseline_preset_sha256']
    figures=read(OUT/'figures.json');assert figures['figure_pairs']==12
    skills=[]
    for name in ('control-stability-research','experimental-design'):
        path=Path.home()/'.codex/skills'/name;dest=OUT/'skills-used'/name
        shutil.copytree(path,dest,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        skills.append(dict(name=name,source=str(path),skill_sha256=sha(path/'SKILL.md'),snapshot=str(dest.relative_to(ROOT))))
    write(OUT/'skills-used.json',skills)
    analysis=read(OUT/'analysis.json')
    write(OUT/'summary.json',dict(outcome='diagnosis_complete_baseline_retained',new_research_runs=800,
                                cohorts=analysis['cohorts'],unique_inputs=read(OUT/'input-distinctness.json')['treatments'],
                                figure_pairs=12,controller_changed=False,new_controller_validation=False,
                                source_selection_sha256=plan['source_selection_sha256'],baseline_preset_sha256=plan['baseline_preset_sha256'],
                                audit_sha256={p.name:sha(p) for p in audits},
                                next_priority='Robust pulse disturbance observation/compensation with reference transient and noise-action gates'))
    files=set()
    for name in (OUT.relative_to(ROOT),SOURCE.relative_to(ROOT)/'validation',Path('src/controlstresslab'),Path('scripts'),Path('tests'),Path('skills/control-stability-research')):
        files.update(p for p in (ROOT/name).rglob('*') if p.is_file() and '__pycache__' not in p.parts)
    for name in ('selection.json','decision.json','linear-models.json','independent-audit.json'):files.add(SOURCE/name)
    for name in ('configs/active-second-order-observer.json','configs/experiment-second-order-observer.json',
                 'configs/active-second-order-pid-papers.json','configs/experiment-second-order-pid-papers.json',
                 'outputs/compensation-followup-2026-11-02/plan.json','docs/OBSERVER_RESIDUAL_DIAGNOSIS_PROTOCOL.md',
                 'docs/OBSERVER_RESIDUAL_RESULTS.md','README.md','CHANGELOG.md','pyproject.toml','LICENSE','run_gui.py','Start-SecondOrder-Observer.cmd'):
        files.add(ROOT/name)
    files.update((ROOT/'docs/design').glob('observer-residual-*'));files=sorted(files)
    def fingerprint(p):return p.relative_to(ROOT).as_posix(),sha(p)
    with ThreadPoolExecutor(max_workers=8) as pool:hashes=dict(pool.map(fingerprint,files))
    with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in files:z.write(p,p.relative_to(ROOT).as_posix())
        z.writestr('EVIDENCE-MANIFEST.json',json.dumps(dict(files=hashes,scope='800 new paired diagnostic simulations plus exact 320 source comparison records; no new portable or controller release'),indent=2))
    with zipfile.ZipFile(archive) as z:
        assert len(z.namelist())==len(hashes)+1
        for name,h in hashes.items():assert hashlib.sha256(z.read(name)).hexdigest()==h,name
    receipt=dict(path=str(archive),bytes=archive.stat().st_size,files=len(hashes)+1,sha256=sha(archive),member_hashes_verified=True,
                 new_research_runs=800,figure_pairs=12,outcome='diagnosis_complete_baseline_retained')
    write(archive.with_suffix('.json'),receipt);print(json.dumps(receipt,ensure_ascii=False))
if __name__=='__main__':main()
