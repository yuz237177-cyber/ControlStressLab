"""Check a pending-goal checkpoint without asserting successful controller delivery."""
import ast,hashlib,json,re
from html.parser import HTMLParser
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];BASE=ROOT/'outputs/preview-tenth-second-2026-11-03';OUT=BASE/'checkpoint-2026-11-03'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
class Links(HTMLParser):
    def __init__(self):super().__init__();self.items=[]
    def handle_starttag(self,tag,attrs):self.items.extend(v for k,v in attrs if k in ('href','src'))
def main():
    target=OUT/'delivery-checks.json'
    if target.exists():raise FileExistsError(target)
    evidence=read(OUT/'evidence-index.json');assert not evidence['goal_achieved']
    assert evidence['research_trajectories']==evidence['independently_audited_trajectories']==12320
    for name,h in evidence['source_sha256'].items():assert sha(ROOT/name)==h,name
    parser=Links();parser.feed((OUT/'report.html').read_text(encoding='utf-8'))
    assert all((OUT/p).is_file() for p in parser.items)
    figures=list(OUT.glob('*.png'));assert len(figures)==8
    for p in figures:
        for ext in ('.png','.svg'):
            member=p.with_suffix(ext);assert member.stat().st_size>1000
            assert sha(member)==sha(ROOT/'docs/design'/('preview-010-checkpoint-'+member.name))
    doc=ROOT/'docs/PREVIEW_TENTH_SECOND_CHECKPOINT.md'
    links=re.findall(r'\]\(([^)]+)\)',doc.read_text(encoding='utf-8'));assert all((doc.parent/p).is_file() for p in links)
    for suffix,h in (('','68d811fd2bf099c4d8db18dc79748e46d2e1cdef3be5a19c2bd321c523e21ee5'),
        ('-r2','f866cf930f9ca33da0d25e1c42443090e1ae824acb9ec73e8d6c6b11d0ad44d7')):
        freeze=BASE/f'frozen{suffix}/selection.json';assert sha(freeze)==h
        for name,value in read(freeze)['source_sha256'].items():assert sha(ROOT/name)==value and sha(freeze.parent/'source'/name)==value
    snapshot=ROOT/'outputs/filtered-predictor-2026-11-02/filtered_smith_dob/development-recovered/source';modules=list((ROOT/'src/controlstresslab').glob('*.py'))
    assert len(modules)==61 and all(sha(p)==sha(snapshot/p.name) for p in modules)
    old=ROOT/'dist/ControlStressLab-five-percent-research-evidence-2026-11-03.zip'
    assert sha(old)=='3ef52058d97e137b9c3d17386862e01d1066ed6445f5e135477b2f11780f5482'
    files=list((ROOT/'scripts').glob('*preview*.py'))+[ROOT/'scripts/research_development_phase.py']
    for p in files:ast.parse(p.read_text(encoding='utf-8-sig'))
    receipt=dict(passed=True,goal_achieved=False,scope='Pending-goal checkpoint integrity, not a controller qualification',
        research_trajectories=12320,independently_audited_trajectories=12320,figure_pairs=8,html_links=len(parser.items),document_links=len(links),
        unchanged_product_modules=61,old_frozen_sources_and_archive_unchanged=True,syntax_files=len(files),
        visually_reviewed=['frozen-checks','failure-92'],full_product_tests_rerun=False)
    target.write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(receipt),flush=True)
if __name__=='__main__':main()
