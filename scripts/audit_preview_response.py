"""Independent Python 3.9 re-derivation of all response triggers and inherited schedules."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import sys
import audit_preview_evidence_guard as a
import check_preview_guard_gap as gap
from audit_preview_evidence_guard import read,sha,physical,dlsim

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs/preview-response-10'


def response(r,log,raw):
    mode=r['candidate_id']
    ctl=r['controller']
    params=r['parameters'].copy()
    assert ctl['type']=='PreviewResponseMPC' and mode==params.pop('response_mode')==ctl['response_mode']
    assert mode in (52,53,54,55)
    assert (params.pop('light_arm'),params.pop('heavy_arm'))==(45,46)
    m=r['estimated_mass']
    assert m<=.8 and ctl['sampling']['measurement_delay_s']==.1
    assert ctl['guard_thresholds_m']==[.008,.020,-.010] and ctl['guard_prior_pair']==[.1,.97]
    u=[float(x['applied_input']) for x in raw[:-1]]+[0.]
    y=dlsim(physical(m,.02),u,x0=[0.,0.])[1][:,0]
    first=None
    events=set()
    count=0
    prev=False
    for k,v in enumerate(log):
        arm=45 if v['reserve_active']=='True' else 40
        assert int(v['guard_arm'])==arm
        if arm==45:
            assert k>=294 and v['mass_frozen']=='True'
        enabled=arm==45 and k<=422 and v['reserve_confirmed_before']=='False'
        count+=int(enabled)
        assert v['guard_enabled']==str(enabled) and float(v['guard_prior'])==.1
        measured=float(raw[k]['measurement'])
        residual=measured-y[k-5] if arm==45 else 0.
        assert abs(residual-float(v['guard_residual']))<1e-10
        trigger=enabled and residual<=-.01
        if trigger and first is None:
            first=k
            events.add(k)
        boosted=trigger and ((mode==53 and k==first) or (mode==54 and k<first+10) or
                              (mode==55 and measured<float(raw[k]['reference'])))
        assert float(v['guard_boost'])==(.045 if boosted else 0.)
        if prev!=boosted:
            events.add(k)
        prev=boosted
    base=dict(r,candidate_id=34,parameters=params,controller=dict(ctl,type='PreviewWidthWindowMPC'))
    inherited,_=a.seven.schedule(base,log)
    return sorted(events.union(inherited)),count


# Both the parent and spawned Windows workers use the independent rule above.
a.schedule=gap.schedule=response

if __name__=='__main__':
    if not __debug__ or sys.version_info[:3]!=(3,9,13):
        raise RuntimeError('Use independent Python 3.9.13 with assertions')
    folder=OUT/'screen'
    plan=read(folder/'plan.json')
    assert plan['expected_runs']==112 and len(set(plan['input_sha256']))==28
    assert plan['input_sha256']==[c['baseline']['input_sha256'] for c in plan['cases']]
    for k,v in plan['source_sha256'].items():
        assert sha(ROOT/k)==v
    key=OUT/'auditor.sha256'
    if key.exists():
        assert key.read_text().strip()==sha(Path(__file__))
    else:
        key.write_text(sha(Path(__file__)))
    result=a.audit(folder,5)
    assert result['passed'] and result['schedule_steps']==67200
    with ProcessPoolExecutor(max_workers=4) as pool:
        gap.check(folder,pool)
    print({k:result[k] for k in ('records','passed','causal_prefix_pairs','max_physical_error','max_sampled_epigraph_KKT')})
