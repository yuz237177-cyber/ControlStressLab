"""Cross-artifact checks for frozen research, untouched new inputs and preserved product."""
import ast,hashlib,json,re,zipfile
from html.parser import HTMLParser
from pathlib import Path
from preview_evidence_catalog import software_ledger,active_round
ROOT=Path(__file__).resolve().parents[1];BASE=ROOT/'outputs/preview-tenth-second-2026-11-03';OUT=BASE/'report'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
class Links(HTMLParser):
    def __init__(self):super().__init__();self.items=[]
    def handle_starttag(self,tag,attrs):self.items.extend(v for k,v in attrs if k in ('href','src'))
def main():
    target=OUT/'delivery-checks.json'
    if target.exists():raise FileExistsError(target)
    s=read(OUT/'summary.json');round_number,suffix=active_round();software=software_ledger()
    assert s['finite_study_passed'] and s['active_round']==round_number and round_number in (3,4)
    assert s['development_cases']=={3:424,4:596}[round_number] and s['fresh_cases']==172 and s['new_research_executions']>=12320
    active_suffix=suffix
    assert s['full_raw_research_trajectories']==s['new_research_executions'] and s['software_feedback_executions']==software['feedback_executions']
    goal=read(ROOT/'docs/FIVE_PERCENT_TARGET.json');assert goal['maximum_measurement_delay_s']==.1 and goal['input_limit_N']==5
    assert not goal['disturbance_preview_allowed'] and not goal['true_state_or_mass_access_allowed']
    assert goal['user_confirmed'] and goal['reference_preview_allowed'] and goal['advance_motion_allowed']
    first=read(BASE/'validation/summary.json');assert first['preview_passes']==170 and first['conclusion']=='failed_fresh_cases_no_retuning_on_this_set'
    freezes=[]
    for suffix in ('','-r2','-r3','-r4')[:round_number]:
        freeze=read(BASE/f'frozen{suffix}/selection.json');plan=read(BASE/f'validation{suffix}/plan.json')
        assert freeze['created']<plan['created'] and freeze['unseen_design_not_generated_yet']
        assert sha(BASE/f'frozen{suffix}/selection.json')==plan['freeze_sha256']
        for name,h in freeze['source_sha256'].items():
            assert sha(ROOT/name)==h and sha(BASE/f'frozen{suffix}/source'/name)==h,name
        observed=read(BASE/f'frozen{suffix}/observed-input-index.json')
        assert not set(plan['input_sha256'])&observed.keys() and len(set(plan['input_sha256']))==172
        freezes.append(plan)
    for i,plan in enumerate(freezes):
        for prior in freezes[:i]:assert not set(plan['input_sha256'])&set(prior['input_sha256'])
    assert sha(BASE/'frozen/selection.json')=='68d811fd2bf099c4d8db18dc79748e46d2e1cdef3be5a19c2bd321c523e21ee5'
    assert sha(BASE/'frozen-r2/selection.json')=='f866cf930f9ca33da0d25e1c42443090e1ae824acb9ec73e8d6c6b11d0ad44d7'
    second=read(BASE/'validation-r2/summary.json');assert second['preview_passes']==168 and second['conclusion']=='failed_fresh_cases_no_retuning_on_this_set'
    if round_number==4:
        third=read(BASE/'validation-r3/summary.json');assert third['preview_passes']==171 and third['conclusion']=='failed_fresh_cases_no_retuning_on_this_set'
        assert sha(BASE/'frozen-r3/selection.json')=='e712405ab70f4752d15f221e29ea32541b3fe0fb0009c60f3819e8aad7f7669f'
    allpaths=[];audited=0;qp=0;causal=0
    for file in sorted(BASE.rglob('results.json')):
        if not (file.parent/'summary.json').exists():continue
        receipt=read(file.parent/'independent-raw-audit.json');assert receipt['passed']
        for name,h in receipt['files_sha256'].items():assert sha(BASE/name)==h,name
        rs=read(file);assert receipt['records']==len(rs)
        audited+=len(rs);qp+=receipt['sampled_QP_checks'];causal+=receipt['causal_prefix_pairs']
        allpaths += [r['trace_file'] for r in rs]
    assert audited==len(allpaths)==len(set(allpaths))==s['new_research_executions']
    assert qp==s['independent_QP_checks'] and causal==s['causal_prefix_pairs']
    final=read(BASE/f'frozen{active_suffix}/selection.json')['chosen'];rs=read(BASE/f'validation{active_suffix}/results.json')
    for r in rs:
        if r['method']=='preview':assert r['passed'] and r['parameters']==final['parameters']
    assert len([r for r in rs if r['method']=='preview'])==172
    last=read(BASE/f'long{active_suffix}/results.json');assert len(last)==12 and all(r['long_recovery_passed'] for r in last)
    profile=read(ROOT/'configs/research-preview-010.json');assert profile['controller']['parameters']==final['parameters']
    assert profile['evidence']['frozen_selection_sha256']==sha(BASE/f'frozen{active_suffix}/selection.json')
    parser=Links();parser.feed((OUT/'report.html').read_text(encoding='utf-8'))
    assert all((OUT/x).is_file() for x in parser.items)
    assert sum(x.endswith('/trace.csv') for x in parser.items)==s['new_research_executions']
    doc=ROOT/'docs/PREVIEW_TENTH_SECOND_RESULTS.md';links=re.findall(r'\]\(([^)]+)\)',doc.read_text(encoding='utf-8'))
    missing=[x for x in links if not x.startswith('http') and not x.startswith('../dist/') and
        (doc.parent/x).resolve()!=target.resolve() and not (doc.parent/x).is_file()]
    assert not missing,missing
    for name in s['figures']:
        for ext in ('png','svg'):
            path=OUT/f'figures/{name}.{ext}';assert path.stat().st_size>1000
            assert sha(path)==sha(ROOT/f'docs/design/preview-010-{name}.{ext}')
    snapshot=ROOT/'outputs/filtered-predictor-2026-11-02/filtered_smith_dob/development-recovered/source'
    modules=list((ROOT/'src/controlstresslab').glob('*.py'))
    assert len(modules)==61 and all(sha(p)==sha(snapshot/p.name) for p in modules)
    old=ROOT/'dist/ControlStressLab-five-percent-research-evidence-2026-11-03.zip'
    assert sha(old)=='3ef52058d97e137b9c3d17386862e01d1066ed6445f5e135477b2f11780f5482'
    with zipfile.ZipFile(old) as z:manifest=json.loads(z.read('EVIDENCE-MANIFEST.json'))['files']
    for name in ('configs/active-second-order-nominal.json','configs/experiment-second-order-nominal.json','Start-SecondOrder-Nominal.cmd',
        'configs/active-second-order-joint.json','configs/experiment-second-order-joint.json','Start-SecondOrder-Joint.cmd'):
        assert sha(ROOT/name)==manifest[name]
    assert sha(ROOT/'docs/FIVE_PERCENT_TARGET_020_HISTORY.json')==manifest['docs/FIVE_PERCENT_TARGET.json']
    assert read(ROOT/'outputs/preview-fast-equivalence-2026-11-03/receipt.json')['passed']
    scripts=sorted(set(list((ROOT/'scripts').glob('*preview*.py'))))
    for p in scripts:ast.parse(p.read_text(encoding='utf-8-sig'))
    receipt=dict(passed=True,finite_study_passed=True,development_cases=s['development_cases'],fresh_cases=172,long_checks=12,
        prior_failed_rounds_preserved=round_number-1,new_fresh_round=round_number,inputs_disjoint_from_observed=True,
        research_executions=s['new_research_executions'],raw_trajectories=s['new_research_executions'],software_feedback_executions=software['feedback_executions'],
        independently_checked_QPs=qp,causal_prefix_pairs=causal,unchanged_product_modules=61,
        old_presets_launchers_archive_unchanged=True,report_local_links=len(parser.items),document_links=len(links),
        figure_pairs=s['figure_pairs'],syntax_scripts=len(scripts),full_product_tests_rerun=False,
        source_integrated_into_GUI=False,
        scope='Finite declared synthetic task with the prior failed validation rounds preserved')
    target.write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(receipt,ensure_ascii=False))
if __name__=='__main__':main()
