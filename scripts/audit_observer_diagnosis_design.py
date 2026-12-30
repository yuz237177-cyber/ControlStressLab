"""Independently check blocked interventions and the unchanged frozen baseline."""
from copy import deepcopy
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs/observer-residual-diagnosis-2026-11-02'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    target=OUT/'design-audit.json'
    if target.exists():raise FileExistsError(target)
    plan=read(OUT/'plan.json');source=ROOT/plan['source_folder'];original={r['case_id']:r for r in read(source/'validation/results.json') if r['candidate_id']==1}
    for key,path in (('source_results_sha256',source/'validation/results.json'),('source_checksums_sha256',source/'validation/checksums.json'),
                     ('source_selection_sha256',source/'selection.json'),('baseline_preset_sha256',ROOT/'configs/active-second-order-observer.json'),
                     ('protocol_sha256',OUT/'protocol.md')):assert sha(path)==plan[key]
    results=read(OUT/'counterfactuals/results.json');assert len(results)==len(plan['jobs'])==800
    assert {r['case_id'] for r in results}=={j['case_id'] for j in plan['jobs']}
    counts={};reused_noise=0
    for r in results:
        original_r=original[r['original_case_id']];expected=deepcopy(original_r['run_config']);treatment=r['family']
        if treatment in ('noise_off','both_off'):expected['conditions']['noise_std']=0.
        if treatment in ('pulse_off','both_off'):expected['disturbance']['amplitude']=0.
        if treatment=='delay_off':expected['conditions']['measurement_delay_s']=0.
        if treatment=='matched_nominal':expected['controllers'][1]['parameters']['nominal_mass']=expected['plant']['mass_kg']
        assert r['run_config']==expected and r['oracle_diagnostic']==(treatment=='matched_nominal')
        before=read(source/'validation'/original_r['input_file'])['payload'];after=read(OUT/'counterfactuals'/r['input_file'])['payload']
        for key in before:
            if key not in ('noise','disturbance','measurement_delay_s'):assert before[key]==after[key],(r['case_id'],key)
        assert after['noise']==([0.]*len(before['noise']) if treatment in ('noise_off','both_off') else before['noise'])
        assert after['disturbance']==([0.]*len(before['disturbance']) if treatment in ('pulse_off','both_off') else before['disturbance'])
        assert after['measurement_delay_s']==(0. if treatment=='delay_off' else before['measurement_delay_s'])
        if treatment not in ('noise_off','both_off'):reused_noise+=1
        counts[treatment]=counts.get(treatment,0)+1
    assert set(counts.values())=={160}
    result=dict(passed=True,blocks=160,checks=counts,unchanged_noise_vectors=reused_noise,
                source_selection_sha256=plan['source_selection_sha256'],baseline_preset_unchanged=True,
                oracle_diagnostic='matched_nominal uses actual mass offline; excluded from deployable candidates',
                scope='Factor identity and recorded input equality; no population inference or hardware claim')
    target.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))
if __name__=='__main__':main()
