"""Check a frozen source preset and promote only after independent acceptance."""
from copy import deepcopy
import json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from controlstresslab.experiment import atomic_json,sha,validate_config
from controlstresslab.active_design import validate_config as validate_active
OUT=ROOT/'outputs/nominal-feedback-2026-11-03';PHASE=OUT/'nominal_feedback'

def read(p):return json.loads(p.read_text(encoding='utf-8'))
def candidate():
    selection=read(PHASE/'selection.json');plan=read(OUT/'plan.json');active=deepcopy(plan['active'])
    active['base']['name']='二阶抗扰 · 固定名义模型协调（验收研究预设）'
    active['base']['controllers'][1]['parameters']=deepcopy(selection['candidate']['parameters'])
    validate_config(active['base']);validate_active(active);return active

def preview():
    from controlstresslab.frequency_model import compile_model,pole_summary
    from controlstresslab.frequency_validation import consistency,sine_check
    folder=OUT/'frequency-check'
    if folder.exists():raise FileExistsError(folder)
    folder.mkdir();active=candidate();atomic_json(OUT/'candidate-active.json',active);atomic_json(OUT/'candidate-experiment.json',active['base'])
    base=deepcopy(active['base']);base['conditions']['measurement_delay_s']=.3
    model=compile_model(base,'PID_aw');poles=pole_summary(model);step,_=consistency(base,model,folder);sine=sine_check(base,model,poles,folder)
    passed=poles['state']=='stable' and step['state']=='passed' and sine['state']=='passed'
    atomic_json(folder/'model.json',model);atomic_json(folder/'acceptance.json',dict(passed=passed,step=step,sine=sine,internal=poles,
        selection_sha256=sha(PHASE/'selection.json'),candidate_sha256=sha(OUT/'candidate-active.json'),scope='One delayed source implementation consistency check; full finite grid separately audited'))
    assert passed;print('Frozen candidate configuration and step/sine consistency passed.')

def promote():
    decision=read(PHASE/'decision.json');assert decision['performance_gates_passed'] and all(decision['checks'].values())
    audits=[OUT/'selection-audit.json',OUT/'validation-summary-audit.json',PHASE/'independent-audit.json',OUT/'frequency-check/acceptance.json',OUT/'gui-check/acceptance.json']
    assert all(read(p)['passed'] for p in audits)
    assert read(PHASE/'independent-audit.json')['total_runs']==5208 and read(PHASE/'independent-audit.json')['models']['models']==160
    assert sha(PHASE/'selection.json')==decision['selection_sha256'];plan=read(OUT/'plan.json')
    assert sha(ROOT/plan['baseline_config_file'])==plan['baseline_preset_sha256']
    active=candidate();assert active==read(OUT/'candidate-active.json')
    files={ROOT/'configs/active-second-order-nominal.json':active,ROOT/'configs/experiment-second-order-nominal.json':active['base']};launcher=ROOT/'Start-SecondOrder-Nominal.cmd'
    if any(p.exists() for p in files) or launcher.exists():raise FileExistsError('Preserve existing nominal presets')
    for p,v in files.items():atomic_json(p,v)
    launcher.write_bytes((ROOT/'Start-SecondOrder-Joint.cmd').read_bytes().replace(b'active-second-order-joint.json',b'active-second-order-nominal.json'))
    (PHASE/'performance-decision.json').write_bytes((PHASE/'decision.json').read_bytes())
    decision.update(approved=True,independent_audit_pending=False,outcome='approved_source_research_preset',
        audit_sha256={p.relative_to(ROOT).as_posix():sha(p) for p in audits},preset_sha256={p.relative_to(ROOT).as_posix():sha(p) for p in files})
    atomic_json(PHASE/'decision.json',decision);print('New nominal-model source preset accepted; older presets preserved.')

if __name__=='__main__':
    if sys.argv[1:] == ['promote']:promote()
    else:preview()
