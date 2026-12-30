"""Add a new research preset only after both joint-study audits are complete."""
from copy import deepcopy
import json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from controlstresslab.experiment import atomic_json,sha,validate_config
from controlstresslab.active_design import validate_config as validate_active
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def main():
    out=ROOT/'outputs/pid-observer-reference-2026-11-02';phase=out/'joint_reference_followup'
    initial=ROOT/'outputs/pid-observer-joint-2026-11-02'
    decision=read(phase/'decision.json');assert decision['performance_gates_passed'] and all(decision['checks'].values())
    audits=[initial/'selection-audit.json',initial/'joint_observer_pid/independent-audit.json',initial/'joint_observer_pid/linear-audit.json',
            out/'selection-audit.json',out/'validation-summary-audit.json',phase/'independent-audit.json']
    assert all(read(p)['passed'] for p in audits)
    assert read(phase/'independent-audit.json')['models']['models']==160
    selection=read(phase/'selection.json');h=sha(phase/'selection.json');assert h==decision['selection_sha256']
    plan=read(out/'plan.json');assert sha(ROOT/'configs/active-second-order-observer.json')==plan['baseline_preset_sha256']
    active=deepcopy(plan['active']);active['base']['name']='二阶抗扰 · PID与观测补偿协调（联合验收研究预设）'
    active['base']['controllers'][1]['parameters']=deepcopy(selection['candidate']['parameters'])
    validate_config(active['base']);validate_active(active)
    files={ROOT/'configs/active-second-order-joint.json':active,ROOT/'configs/experiment-second-order-joint.json':active['base']}
    launcher=ROOT/'Start-SecondOrder-Joint.cmd'
    if any(p.exists() for p in files) or launcher.exists():raise FileExistsError('Preserve prior joint presets')
    for p,v in files.items():atomic_json(p,v)
    launcher.write_bytes((ROOT/'Start-SecondOrder-Observer.cmd').read_bytes().replace(b'active-second-order-observer.json',b'active-second-order-joint.json'))
    (phase/'performance-decision.json').write_bytes((phase/'decision.json').read_bytes())
    decision.update(approved=True,independent_audit_pending=False,outcome='approved_research_preset',
                    audit_sha256={p.relative_to(ROOT).as_posix():sha(p) for p in audits},
                    preset_sha256={p.relative_to(ROOT).as_posix():sha(p) for p in files})
    atomic_json(phase/'decision.json',decision);print(json.dumps(dict(approved=True,selection_sha256=h)))
if __name__=='__main__':main()
