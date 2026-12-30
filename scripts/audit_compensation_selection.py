"""Independent selection/gate audit; standard library only, no product imports."""
import csv
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / 'outputs/compensation-study-2026-11-02'
FOLLOW = ROOT / 'outputs/compensation-followup-2026-11-02'
METRICS = {'error_max':'normalized_rmse','saturation_max':'saturation_fraction',
           'variation_max':'input_variation_rate'}

def read(p): return json.loads(p.read_text(encoding='utf-8'))
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,v): p.write_text(json.dumps(v,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf-8')

def close(a,b):
    if isinstance(a,dict):
        assert a.keys()==b.keys(),(a.keys(),b.keys())
        for k in a: close(a[k],b[k])
    elif isinstance(a,list):
        assert len(a)==len(b)
        for x,y in zip(a,b): close(x,y)
    elif type(a) in (int,float): assert math.isclose(a,b,rel_tol=1e-10,abs_tol=1e-10),(a,b)
    else: assert a==b,(a,b)

def violation(r,t,key=None):
    keys=[key] if key else list(METRICS)
    return any(r['metrics'][METRICS[k]]>t[k] for k in keys)

def score(rs,t):
    assert all(r['metrics']['status']=='completed' for r in rs)
    excess=[max(0.,(r['metrics'][m]-t[k])/t[k]) for r in rs for k,m in METRICS.items()]
    return [0,sum(violation(r,t) for r in rs),max(excess),sum(excess)/len(excess),
            sum(r['metrics']['normalized_rmse'] for r in rs)/len(rs),
            sum(r['metrics']['input_variation_rate'] for r in rs)/len(rs)]

def group(rs,cid,family=None): return [r for r in rs if r['candidate_id']==cid and (family is None or r['family']==family)]
def avg(rs,key): return sum(r['metrics'][key] for r in rs)/len(rs)

def recovery(root,stage):
    cases=read(root/stage/'plan.json')['cases'];rows=[]
    for r in read(root/stage/'results.json'):
        case=next(c for c in cases if r['case_id']==f"c{r['candidate_id']}_{c['case_id']}")
        release=case.get('release_s',0.);end=r['scenario']['duration_s'];dt=r['scenario']['dt_s']
        with (root/stage/r['trace_file']).open(encoding='utf-8') as f: trace=list(csv.DictReader(f))
        errors=[(float(x['time_s']),abs(float(x['reference'])-float(x['output']))) for x in trace]
        outside=[time for time,error in errors if time>=release and error>.01]
        entry=(max(outside)+dt if max(outside)<end-dt else None) if outside else release
        rows.append(dict(case_id=r['case_id'],candidate_id=r['candidate_id'],family=r['family'],point=r['point'],
                         completed=True,recovery_after_release_s=None if entry is None else entry-release,
                         final_10s_max_abs_error=max(e for time,e in errors if time>=end-10)))
    close(rows,read(root/(stage+'-summary.json'))['cases'])
    return rows

def summary(rs,t):
    count=sum(violation(r,t) for r in rs)
    return dict(runs=len(rs),not_met=count,unsuccessful=count,run_failed=0,
                violations={k:sum(violation(r,t,k) for r in rs) for k in METRICS},
                mean={m:avg(rs,m) for m in METRICS.values()})

def audit(planroot,phase):
    root=planroot/phase['method'];plan=read(planroot/'plan.json');t=plan['active']['thresholds']
    assert sha(planroot/'protocol.md')==plan['protocol_sha256']
    records=read(root/'development/results.json');saved=read(root/'development-decision.json')
    screens=read(root/'linear-screen.json')['candidates'];stable={s['candidate_id'] for s in screens if s['passed']}
    candidates={c['candidate_id']:c for c in phase['candidates']}
    assert {r['candidate_id'] for r in records}==stable
    scores={}
    for cid in sorted(stable):
        rs=group(records,cid);assert len(rs)==80 and all(r['subset']=='search' for r in rs)
        assert {r['stimulus_sha256'] for r in rs}=={c['input_sha256'] for c in plan['training']}
        assert all(next(c for c in r['run_config']['controllers'] if c['name']==r['controller_name'])['parameters']==candidates[cid]['parameters'] for r in rs)
        scores[cid]=score(rs,t)
        close(scores[cid],next(c for c in saved['candidates'] if c['candidate_id']==cid)['score'])
    eligible=[]
    for cid in sorted(stable-{0}):
        gates=all(sum(violation(r,t,k) for r in group(records,cid,f))<=sum(violation(r,t,k) for r in group(records,0,f))
                  for f in ('fresh_domain','boundary') for k in (None,'saturation_max','variation_max'))
        if gates and avg(group(records,cid,'fresh_domain'),'normalized_rmse')<=avg(group(records,0,'fresh_domain'),'normalized_rmse'): eligible.append(cid)
    close(eligible,saved['short_eligible_ids'])
    finalists=sorted(eligible,key=lambda c:(*scores[c],c))[:3];close(finalists,saved['finalist_ids'])
    verdict=read(root/'decision.json')
    receipt=dict(passed=True,development_candidates=len(stable),short_eligible_ids=eligible,finalist_ids=finalists)
    if not finalists:
        assert not verdict['approved'] and not verdict['validation_started'] and verdict['outcome']=='no_development_candidate'
        return receipt
    recover=recovery(root,'recovery-development');longeligible=[]
    for cid in finalists:
        rs=group(recover,cid);base=group(recover,0)
        gates=all(r['recovery_after_release_s'] is not None and r['final_10s_max_abs_error']<=.01 for r in rs)
        gates=gates and all(max(r['recovery_after_release_s'] for r in rs if (r['family']=='initial_offset')==initial)<=max(r['recovery_after_release_s'] for r in base if (r['family']=='initial_offset')==initial)+1e-9 for initial in (True,False))
        gates=gates and next(s for s in screens if s['candidate_id']==cid)['worst_decay_rate_per_s']>=.07958738256713098-1e-9
        if gates: longeligible.append(cid)
    receipt['long_eligible_ids']=longeligible
    if not longeligible:
        assert not verdict['approved'] and not verdict['validation_started'] and verdict['outcome']=='no_recovery_candidate'
        return receipt
    selection=read(root/'selection.json');cid=min(longeligible,key=lambda c:(*scores[c],c));h=sha(root/'selection.json')
    assert selection['candidate']['candidate_id']==cid and selection['candidate']['parameters']==candidates[cid]['parameters']
    close(selection['eligible_ids'],longeligible)
    for key,file in (('master_plan_sha256',planroot/'plan.json'),('development_checksums_sha256',root/'development/checksums.json'),('recovery_checksums_sha256',root/'recovery-development/checksums.json')): assert selection[key]==sha(file)
    assert selection['selected_before_validation']
    new={c['input_sha256'] for c in phase['validation']}
    assert len(new)==160 and not new.intersection(plan['observed_input_sha256'])
    assert not new.intersection(c['input_sha256'] for c in plan['training'])
    observations=read(root/'tuning-observations.json')['inputs'];assert set(observations)==new
    assert all(x['selection_sha256']==h for x in observations.values())
    fresh=read(root/'validation/results.json');assert len(fresh)==320
    paired={}
    for family in ('boundary','fresh_domain'):
        base=group(fresh,0,family);after=group(fresh,1,family);bp={r['stimulus_sha256']:r for r in base};ap={r['stimulus_sha256']:r for r in after}
        assert bp.keys()==ap.keys() and len(bp)==len(base)==len(after)
        paired[family]=dict(baseline=summary(base,t),improved=summary(after,t),
                            repaired=sum(violation(bp[k],t) and not violation(ap[k],t) for k in bp),
                            regressed=sum(not violation(bp[k],t) and violation(ap[k],t) for k in bp))
    close(paired,read(root/'validation-summary.json')['groups'])
    assert {r['stimulus_sha256'] for r in fresh}==new
    for stage in ('validation','recovery-final','scope-final'):
        assert read(root/stage/'config.json')['selection_sha256']==h
        roles=read(root/stage/'plan.json')['candidates']
        assert roles[0]['parameters']==candidates[0]['parameters'] and roles[1]['parameters']==candidates[cid]['parameters']
        assert all(next(c for c in r['run_config']['controllers'] if c['name']==r['controller_name'])['parameters']==roles[r['candidate_id']]['parameters'] for r in read(root/stage/'results.json'))
    final=recovery(root,'recovery-final');scope=recovery(root,'scope-final')
    gates={k:sum(g['improved']['violations'][k] for g in paired.values())<=sum(g['baseline']['violations'][k] for g in paired.values()) for k in METRICS}
    gates['domain_mean']=paired['fresh_domain']['improved']['mean']['normalized_rmse']<=paired['fresh_domain']['baseline']['mean']['normalized_rmse']
    gates['strict_error_improvement']=sum(g['improved']['violations']['error_max'] for g in paired.values())<sum(g['baseline']['violations']['error_max'] for g in paired.values()) or paired['fresh_domain']['improved']['mean']['normalized_rmse']<paired['fresh_domain']['baseline']['mean']['normalized_rmse']
    gates['scope_tail']=all(r['final_10s_max_abs_error']<=.01 for r in scope)
    gates['recovery_tail']=all(r['final_10s_max_abs_error']<=.01 for r in final)
    for initial in (True,False): gates['initial_recovery' if initial else 'pulse_recovery']=max(r['recovery_after_release_s'] for r in group(final,1) if (r['family']=='initial_offset')==initial)<=max(r['recovery_after_release_s'] for r in group(final,0) if (r['family']=='initial_offset')==initial)+1e-9
    close(gates,verdict['checks']);assert all(gates.values()) and verdict['performance_gates_passed']
    receipt.update(selection_sha256=h,selected_id=cid,fresh_input_count=160,paired=paired,checks=gates,
                   freeze_scope='Content checks and matching recorded reservation, not external trusted timestamp attestation')
    return receipt

if __name__=='__main__':
    target=FOLLOW/'selection-audit.json'
    if target.exists(): raise FileExistsError(target)
    results={phase['method']:audit(folder,phase) for folder in (STUDY,FOLLOW) for phase in read(folder/'plan.json')['phases']}
    write(target,dict(passed=True,phases=results,scope='Independent ranking, gates, raw recovery, paired input separation, frozen parameter identity'))
    print(json.dumps({k:{x:v for x,v in row.items() if x not in ('paired','checks')} for k,row in results.items()}))
