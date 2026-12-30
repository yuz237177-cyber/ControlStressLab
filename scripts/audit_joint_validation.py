"""Check report numbers and every registered fresh input using raw record metrics."""
import hashlib,json,math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'outputs/pid-observer-reference-2026-11-02';PHASE=OUT/'joint_reference_followup'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def main():
    target=OUT/'validation-summary-audit.json'
    if target.exists():raise FileExistsError(target)
    selection=read(PHASE/'selection.json');h=hashlib.sha256((PHASE/'selection.json').read_bytes()).hexdigest();assert selection['selected_before_validation']
    planned={c['input_sha256'] for c in read(OUT/'plan.json')['phases'][0]['validation']};registry=read(PHASE/'tuning-observations.json')['inputs']
    assert len(planned)==160 and set(registry)==planned and all(v['selection_sha256']==h for v in registry.values())
    records=read(PHASE/'validation/results.json');saved=read(PHASE/'validation-summary.json');assert saved['selection_sha256']==h
    metrics={'error_max':'normalized_rmse','saturation_max':'saturation_fraction','variation_max':'input_variation_rate'};limits={'error_max':.25,'saturation_max':.1,'variation_max':2.}
    for family,summary in saved['groups'].items():
        paired={}
        for cid,role in ((0,'baseline'),(1,'improved')):
            rs=[r for r in records if r['family']==family and r['candidate_id']==cid];paired[cid]={r['stimulus_sha256']:r for r in rs};s=summary[role]
            assert s['runs']==len(rs) and s['run_failed']==0 and s['unsuccessful']==s['not_met']==sum(bool(r['issues']) for r in rs)
            for key,m in metrics.items():
                assert s['violations'][key]==sum(r['metrics'][m]>limits[key] for r in rs)
                assert math.isclose(s['mean'][m],math.fsum(r['metrics'][m] for r in rs)/len(rs),rel_tol=1e-12,abs_tol=1e-12)
        assert paired[0].keys()==paired[1].keys()
        assert summary['repaired']==sum(bool(r['issues']) and not paired[1][k]['issues'] for k,r in paired[0].items())
        assert summary['regressed']==sum(not r['issues'] and bool(paired[1][k]['issues']) for k,r in paired[0].items())
    result=dict(passed=True,fresh_inputs=160,paired_runs=320,exact_registry_matches_plan=True,summary_matches_record_metrics=True,
                selection_sha256=h,scope='Content and recorded local freeze consistency; not a third-party trusted timestamp')
    target.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))
if __name__=='__main__':main()
