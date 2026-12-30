"""Predeclared, finite complete-matrix diagnosis; no closed-loop trial runs."""
from copy import deepcopy
import itertools,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from controlstresslab.compensation_model import linearize
from controlstresslab.experiment import atomic_json,sha
OUT=ROOT/'outputs/nominal-model-diagnosis-2026-11-03'

def read(p):return json.loads(p.read_text(encoding='utf-8'))
def main():
    if OUT.exists():raise FileExistsError(OUT)
    OUT.mkdir();protocol=ROOT/'docs/NOMINAL_MODEL_DIAGNOSIS_PROTOCOL.md'
    (OUT/'protocol.md').write_bytes(protocol.read_bytes());(OUT/'runner-source.py').write_bytes(Path(__file__).read_bytes())
    base=read(ROOT/'configs/active-second-order-joint.json')['base'];old=read(ROOT/'outputs/filtered-predictor-2026-11-02/plan.json');rows=[]
    for structure,nominal,mass,delay in itertools.product(('current_dob','filtered_candidate_5'),(.25,.35,.5,.65,.8,1.,1.3,1.8),(.5,1.15,1.8),(0.,.16,.3)):
        c=deepcopy(base);p=deepcopy(base['controllers'][1]['parameters'] if structure=='current_dob' else old['phases'][0]['candidates'][5]['parameters'])
        p['nominal_mass']=nominal;c['controllers'][1]['parameters']=p;c['plant']['mass_kg']=mass;c['conditions']['measurement_delay_s']=delay
        model=linearize(c)
        import numpy as np
        rho=float(max(abs(np.linalg.eigvals(np.array(model['closed']['A'])))))
        rows.append(dict(structure=structure,nominal_mass=nominal,mass_kg=mass,delay_s=delay,plant=c['plant'],model=model,
                         spectral_radius=rho,decay_rate_per_s=-math.log(rho)/.02))
    atomic_json(OUT/'models.json',dict(entries=rows,closed_loop_runs=0,protocol_sha256=sha(protocol),baseline_sha256=sha(ROOT/'configs/active-second-order-joint.json')))
    summary=[]
    for structure,nominal in itertools.product(('current_dob','filtered_candidate_5'),(.25,.35,.5,.65,.8,1.,1.3,1.8)):
        rs=[r for r in rows if r['structure']==structure and r['nominal_mass']==nominal];worst=max(rs,key=lambda r:r['spectral_radius'])
        summary.append(dict(structure=structure,nominal_mass=nominal,non_schur=sum(r['spectral_radius']>=1-1e-8 for r in rs),
            worst_spectral_radius=worst['spectral_radius'],minimum_decay_rate_per_s=worst['decay_rate_per_s'],worst_mass=worst['mass_kg'],worst_delay=worst['delay_s']))
    atomic_json(OUT/'summary.json',dict(points=len(rows),rows=summary));print(json.dumps(summary))

if __name__=='__main__':main()
