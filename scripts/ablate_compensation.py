"""Post-freeze explanatory ablations on observed inputs, no reselection."""
from copy import deepcopy
import run_compensation_study as study
from controlstresslab.experiment import atomic_json,sha

def main():
    root=study.ROOT/'outputs/compensation-followup-2026-11-02/pid_dob_followup'
    study.PROTOCOL=study.ROOT/'docs/COMPENSATION_ABLATION_PROTOCOL.md'
    target=root/'ablations'
    if target.exists():raise FileExistsError(target)
    target.mkdir();plan=study.read(root.parent/'plan.json');selection=study.read(root/'selection.json')
    candidates=[];logs=[]
    for index,(label,change) in enumerate((('prediction_only',dict(dob_gain=0.)),('disturbance_only',dict(prediction_weight=0.)),('tuned_pid_only',dict(dob_gain=0.,prediction_weight=0.))),1):
        p=dict(selection['candidate']['parameters'],**change);candidate=dict(candidate_id=index,method=label,parameters=p)
        result=study.screen(plan['active']['base'],candidate);logs.append(dict(**candidate,screen=result))
        if result['passed']:candidates.append(candidate)
    atomic_json(target/'plan.json',dict(candidates=logs,selection_sha256=sha(root/'selection.json'),protocol_sha256=sha(study.PROTOCOL),input_scope='observed development only, no reselection'))
    if candidates:study.stage(target/'development',plan['active'],plan['training'],candidates,'ablation',sha(root/'selection.json'))
    print([(x['method'],x['screen']['passed']) for x in logs])

if __name__=='__main__':main()
