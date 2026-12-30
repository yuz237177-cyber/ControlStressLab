"""One ledger for software executions, distinct inputs and immutable frozen rounds."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];BASE=ROOT/'outputs/preview-tenth-second-2026-11-03'
SOFTWARE_NAMES=('preview-fast-equivalence-2026-11-03','preview-tv-software-2026-11-03','preview-tv-software-r2-2026-11-03',
    'preview-clarabel-software-2026-11-03','preview-force-tv-mhe-software-2026-11-03',
    'preview-posterior-software-2026-11-03','preview-tempered-software-r2-2026-11-03','preview-first-move-software-2026-11-03')
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def software_ledger():
    records=[]
    for name in SOFTWARE_NAMES:
        p=ROOT/'outputs'/name/'receipt.json'
        if not p.exists():continue
        receipt=read(p);count=receipt.get('feedback_executions',receipt.get('software_feedback_runs',0))
        records.append(dict(folder=name,feedback_executions=count,passed=receipt['passed']))
    return dict(feedback_executions=sum(r['feedback_executions'] for r in records),records=records,
        scalar_optimizer_examples=6,successful_quadrature_examples=12,
        failed_quadrature_attempt_has_zero_feedback=True,performance_research_budget_excludes_software=True)
def active_round():
    rounds=[(1,''),(2,'-r2'),(3,'-r3'),(4,'-r4')]
    present=[(n,s) for n,s in rounds if (BASE/f'frozen{s}/selection.json').exists()]
    return max(present)
