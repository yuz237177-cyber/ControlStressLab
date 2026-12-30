"""Check the accepted preset against its compiled sampled reference channel."""
import json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from controlstresslab.frequency_model import compile_model,pole_summary
from controlstresslab.frequency_validation import consistency,sine_check
from controlstresslab.experiment import atomic_json,sha
def main():
    out=ROOT/'outputs/pid-observer-reference-2026-11-02/frequency-check'
    if out.exists():raise FileExistsError(out)
    out.mkdir();path=ROOT/'configs/experiment-second-order-joint.json';base=json.loads(path.read_text(encoding='utf-8'))
    base['conditions']['measurement_delay_s']=.3
    model=compile_model(base,'PID_aw');poles=pole_summary(model);step,_=consistency(base,model,out);sine=sine_check(base,model,poles,out)
    atomic_json(out/'model.json',model);atomic_json(out/'acceptance.json',dict(passed=poles['state']=='stable' and step['state']=='passed' and sine['state']=='passed',
                preset_sha256=sha(path),measurement_delay_s=.3,step=step,sine=sine,internal=poles,
                scope='Source implementation consistency at one declared delayed model; full finite grid separately audited'))
    assert step['state']=='passed' and sine['state']=='passed';print(json.dumps(dict(step=step,sine=sine)))
if __name__=='__main__':main()
