"""Final cross-artifact and preservation checks before evidence packaging."""
import ast,hashlib,json,re,zipfile
from html.parser import HTMLParser
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'outputs/nominal-feedback-2026-11-03';PHASE=OUT/'nominal_feedback'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
class Links(HTMLParser):
    def __init__(self):super().__init__();self.items=[]
    def handle_starttag(self,tag,attrs):
        self.items.extend(v for k,v in attrs if k in ('href','src'))
def main():
    target=OUT/'delivery-checks.json'
    if target.exists():raise FileExistsError(target)
    plan=read(OUT/'plan.json');summary=read(OUT/'summary.json');decision=read(PHASE/'decision.json')
    assert decision['approved'] and summary['decision']==decision
    assert summary['new_closed_loop_runs']==5208 and summary['intervals']==3600000
    assert sha(ROOT/plan['baseline_config_file'])==plan['baseline_preset_sha256']
    assert sha(ROOT/'outputs/filtered-predictor-2026-11-02/plan.json')==plan['source_plan_sha256']
    assert sha(ROOT/'outputs/nominal-model-diagnosis-2026-11-03/summary.json')==plan['diagnosis_sha256']
    for name,h in decision['audit_sha256'].items():assert sha(ROOT/name)==h
    for name,h in decision['preset_sha256'].items():assert sha(ROOT/name)==h
    new=read(ROOT/'configs/active-second-order-nominal.json');assert new==read(OUT/'candidate-active.json')
    before=plan['active']['base']['controllers'][1]['parameters'];after=new['base']['controllers'][1]['parameters']
    assert {k:(before[k],after[k]) for k in before if before[k]!=after[k]}=={'nominal_mass':(.5,.65)}
    assert 'active-second-order-nominal.json' in (ROOT/'Start-SecondOrder-Nominal.cmd').read_text(encoding='utf-8')
    snapshot=ROOT/'outputs/filtered-predictor-2026-11-02/filtered_smith_dob/development-recovered/source'
    sources=list((ROOT/'src/controlstresslab').glob('*.py'))
    assert all(sha(p)==sha(snapshot/p.name) for p in sources)
    with zipfile.ZipFile(ROOT/'dist/ControlStressLab-filtered-predictor-evidence-2026-11-02.zip') as z:
        old=json.loads(z.read('EVIDENCE-MANIFEST.json'))['files']
    for name in ('configs/active-second-order-joint.json','configs/experiment-second-order-joint.json','Start-SecondOrder-Joint.cmd'):
        assert sha(ROOT/name)==old[name]
    parser=Links();parser.feed((OUT/'report.html').read_text(encoding='utf-8'))
    assert all((OUT/name).is_file() for name in parser.items)
    doc=ROOT/'docs/NOMINAL_FEEDBACK_RESULTS.md';links=re.findall(r'\]\(([^)]+)\)',doc.read_text(encoding='utf-8'))
    missing=[name for name in links if not name.startswith('http') and not (doc.parent/name).is_file() and not name.startswith('../dist/')]
    assert not missing,missing
    for name in summary['figures']:
        for ext in ('png','svg'):
            image=OUT/f'figures/{name}.{ext}';assert image.stat().st_size>1000
            assert sha(image)==sha(ROOT/f'docs/design/nominal-feedback-{name}.{ext}')
    scripts=('diagnose_nominal_model.py','refine_nominal_feedback.py','audit_nominal_diagnosis.py','audit_nominal_validation.py','finalize_nominal_feedback.py','report_nominal_feedback.py','package_nominal_feedback.py','verify_nominal_delivery.py','audit_pid_observer_joint.py','check_compensation_evidence.py')
    for name in scripts:ast.parse((ROOT/'scripts'/name).read_text(encoding='utf-8'))
    result=dict(passed=True,report_local_links=len(parser.items),result_document_links=len(links),figure_pairs=summary['figure_pairs'],
        unchanged_product_modules=len(sources),old_presets_and_launcher_unchanged=True,changed_parameter_only='nominal_mass 0.5 -> 0.65',
        research_runs=5208,intervals=3600000,fresh_metric_regressions=len(summary['fresh_metric_regressions']),syntax_scripts=len(scripts),
        visually_reviewed=['fresh-overview','development-all','decay-grid','diagnosis-screen','long-recovery','fresh-largest-loss','GUI experiment-result'])
    target.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))
if __name__=='__main__':main()
