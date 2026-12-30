"""Count distinct physical stimuli after interventions without pseudoreplication."""
import hashlib,json,math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs/observer-residual-diagnosis-2026-11-02'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def normalize(v):
    if type(v) in (int,float):return float(v)
    if isinstance(v,dict):return {k:normalize(x) for k,x in v.items()}
    if isinstance(v,list):return [normalize(x) for x in v]
    return v
def main():
    target=OUT/'input-distinctness.json'
    if target.exists():raise FileExistsError(target)
    rs=read(OUT/'counterfactuals/results.json');summary={}
    for treatment in ('noise_off','pulse_off','both_off','delay_off','matched_nominal'):
        groups={}
        for r in (r for r in rs if r['family']==treatment):
            payload=read(OUT/'counterfactuals'/r['input_file'])['payload']
            h=hashlib.sha256(json.dumps(normalize(payload),sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
            assert h==r['stimulus_sha256'];groups.setdefault(h,[]).append(r)
        for group in groups.values():
            first=group[0]
            assert all(math.isclose(x['metrics']['normalized_rmse'],first['metrics']['normalized_rmse'],rel_tol=1e-12,abs_tol=1e-12) and bool(x['issues'])==bool(first['issues']) for x in group)
        summary[treatment]=dict(paired_positions=160,unique_physical_inputs=len(groups),unique_unmet_inputs=sum(bool(v[0]['issues']) for v in groups.values()),
                                duplicates=sum(len(v)-1 for v in groups.values()))
    result=dict(passed=True,treatments=summary,scope='Paired counts retain original positions; transformed duplicate inputs are not independent repetitions')
    target.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))
if __name__=='__main__':main()
