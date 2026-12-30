"""Preserve full matrices for the baseline and frozen/development observation."""
import run_compensation_study as study
from controlstresslab.compensation_model import linearize
from controlstresslab.experiment import atomic_json,sha

def main(root):
    path=root/'linear-models.json'
    if path.exists():raise FileExistsError(path)
    plan=study.read(root.parent/'plan.json');active=plan['active']
    phase=next(x for x in plan['phases'] if x['method']==root.name)
    if (root/'selection.json').exists():
        selection=study.read(root/'selection.json');chosen=selection['candidate'];role='frozen_candidate'
    else:
        assessed=study.read(root/'development-decision.json')['candidates']
        chosen=min(assessed[1:],key=lambda x:(*x['score'],x['candidate_id'])) if assessed[1:] else None;role='development_observation_only'
    candidates=[phase['candidates'][0]]+([chosen] if chosen is not None else []);entries=[]
    for candidate in candidates:
        for mass in (.5,.825,1.15,1.475,1.8):
            for delay in range(16):
                base=study.value_for(active['base'],candidate);base['plant']['mass_kg']=mass;base['conditions']['measurement_delay_s']=delay*.02
                entries.append(dict(candidate_id=candidate['candidate_id'],role='baseline' if candidate['candidate_id']==0 else role,
                    mass_kg=mass,delay_s=delay*.02,plant=base['plant'],model=linearize(base,study.algorithm_name(candidate))))
    atomic_json(path,dict(entries=entries,selection_sha256=sha(root/'selection.json') if (root/'selection.json').exists() else None,
        scope='160 uncancelled initialized linear branches, not a common Lyapunov certificate or startup/saturation proof'))
    print(root.name,len(entries))

if __name__=='__main__':
    import sys
    from pathlib import Path
    main(Path(sys.argv[1]))
