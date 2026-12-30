"""Only add an observer research preset after all frozen audits pass."""
from copy import deepcopy
from pathlib import Path
import json
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from controlstresslab.experiment import atomic_json,validate_config,sha
from controlstresslab.active_design import validate_config as validate_active

def read(p):return json.loads(p.read_text(encoding='utf-8'))

def main():
    study=ROOT/'outputs/compensation-study-2026-11-02';follow=ROOT/'outputs/compensation-followup-2026-11-02';root=follow/'pid_dob_followup'
    decision=read(root/'decision.json');assert decision['performance_gates_passed'] and all(decision['checks'].values())
    audits=[study/m/'independent-audit.json' for m in ('pid_dob','ladrc','lead_lag')]
    audits += [study/'pid_dob/linear-audit.json',root/'independent-audit.json',root/'ablations/independent-audit.json',follow/'selection-audit.json']
    assert all(read(p)['passed'] for p in audits)
    assert read(root/'independent-audit.json')['total_runs']==4888 and read(root/'independent-audit.json')['models']['models']==160
    assert 'Ran 267 tests' in (study/'full-tests.log').read_text(encoding='utf-8') and '\nOK\n' in (study/'full-tests.log').read_text(encoding='utf-8')
    selection=read(root/'selection.json');h=sha(root/'selection.json');assert h==decision['selection_sha256']
    active=deepcopy(read(follow/'plan.json')['active']);active['base']['name']='二阶抗扰 · 延迟预测与扰动观测PID（研究预设）'
    next(c for c in active['base']['controllers'] if c['name']=='PID_aw')['parameters']=selection['candidate']['parameters']
    active=validate_active(active);validate_config(active['base'])
    files={ROOT/'configs/active-second-order-observer.json':active,ROOT/'configs/experiment-second-order-observer.json':active['base']}
    if any(p.exists() for p in files):raise FileExistsError('Preserve existing presets')
    for p,v in files.items():atomic_json(p,v)
    provisional=root/'performance-decision.json'
    if provisional.exists():raise FileExistsError(provisional)
    provisional.write_bytes((root/'decision.json').read_bytes())
    decision.update(approved=True,independent_audit_pending=False,outcome='approved_research_preset',
                    audit_sha256={p.relative_to(ROOT).as_posix():sha(p) for p in audits},
                    preset_sha256={p.relative_to(ROOT).as_posix():sha(p) for p in files},
                    scope='New source research preset; existing portable binary and baseline presets preserved')
    atomic_json(root/'decision.json',decision);print(json.dumps(dict(approved=True,selection_sha256=h)))

if __name__=='__main__':main()
