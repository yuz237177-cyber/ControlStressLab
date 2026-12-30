"""Independent eighth-group replay. Use isolated Python 3.9, no controller imports."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import math
import os
from pathlib import Path
import sys
from unittest.mock import patch

for var in ('MKL_NUM_THREADS','OPENBLAS_NUM_THREADS','OMP_NUM_THREADS'):
    os.environ[var]='1'

import numpy as np
import audit_preview_reserve_repair as reserve
from audit_preview_reserve_repair import repair, persistence, rows, read, sha
from audit_preview_tenth_second import physical, dlsim, identity

import audit_preview_release as six

import audit_preview_width_window as seven

GAPS=(354,359,366,369,370,372,373,396,400)
horizon=six.horizon
old_offset=six.offset
old_replay=repair.replay_posterior


def offset(j,row,ctl):
    original=old_offset(j,row,ctl)
    if 'guard_arm' not in row:
        return original
    arm=int(row['guard_arm'])
    if arm%2 and row['withdrawn']=='False' and abs(j-390)<48:
        scale=.006 if float(row['estimated_mass'])<=.8 else .014
        original+=scale*(1+math.cos(math.pi*(j-390)/48))/2
    return original+float(row['guard_boost'])


def replay(k,ctl,p,raw,log,nominal,step):
    prior=float(log[k].get('guard_prior',ctl['no_pulse_prior']))
    return old_replay(k,dict(ctl,no_pulse_prior=prior),p,raw,log,nominal,step)


def schedule(record,log,raw):
    cid,ctl=record['candidate_id'],record['controller']
    if cid==34:
        return seven.schedule(record,log)
    assert ctl['type']=='PreviewEvidenceGuardMPC'
    assert ctl['guard_mass_limits']==[.8,1.5] and ctl['guard_min_delay']==5
    assert ctl['guard_thresholds_m']==[.008,.020,-.010] and ctl['guard_prior_pair']==[.1,.97]
    assert ctl['guard_heights_m']==[.006,.014] and ctl['guard_cues_m']==[0.,.020,.045]
    params=record['parameters'].copy()
    la,ha=params.pop('light_arm'),params.pop('heavy_arm')
    assert 41<=la<=51 and 41<=ha<=51
    assert ((la,ha)==(cid,cid) if cid<10000 else cid==10000+100*la+ha)
    shadow=dict(record,candidate_id=34,parameters=params,controller=dict(ctl,type='PreviewWidthWindowMPC'))
    m=record['estimated_mass']
    u=[float(x['applied_input']) for x in raw[:-1]]
    nominal=dlsim(physical(m,.02),u,x0=[0.,0.])[1][:,0]
    lag5=ctl['sampling']['measurement_delay_s']==.1
    group=(la if m<=.8 else ha if m>=1.5 else 40) if lag5 else 40
    steps=0
    events=set()
    first_boost=first_pair=first_suppression=True
    for k,v in enumerate(log):
        code=group if v['reserve_active']=='True' else 40
        assert int(v['guard_arm'])==code
        active=code!=40 and k<=422 and v['reserve_confirmed_before']=='False'
        assert v['guard_enabled']==str(active)
        if code!=40:
            assert k>=294 and v['mass_frozen']=='True'
            now=float(raw[k]['measurement'])-nominal[k-5]
            prev=float(raw[k-1]['measurement'])-nominal[k-6]
        else:
            now=prev=0.
        assert abs(float(v['guard_residual'])-now)<1e-10
        support=(now>=.008 and prev>=.008) or (now<=-.008 and prev<=-.008) or abs(now)>=.020
        silent=active and code in (46,47,48,49,50,51) and not support
        cue={40:0.,41:0.,42:.02,43:.02,44:.045,45:.045,46:0.,47:0.,48:.02,49:.02,50:.045,51:.045}
        boost=cue[code] if active and now<=-.010 else 0.
        assert float(v['guard_prior'])==(.97 if silent else .10)
        assert float(v['guard_boost'])==boost
        if active:
            steps+=1
            if first_boost and boost:
                events.add(k)
                first_boost=False
            if first_pair and support:
                events.add(k)
                first_pair=False
            if first_suppression and silent:
                events.add(k)
                first_suppression=False
    times,_=seven.schedule(shadow,log)
    return sorted(events.union(times)),steps


def audit_chunk(folder,chunk):
    gaps,errors = [],[]
    steps = active_steps = active_cases = 0
    with patch.object(reserve,'future_extra',horizon), \
            patch.object(six,'offset',offset), patch.object(repair,'replay_posterior',replay), patch.object(repair,'duration_prior',seven.duration_prior), \
            patch.object(repair.replay,'first_move_epigraph',reserve.epigraph):
        for r,case in chunk:
            ctl = r['controller']
            assert (ctl['dt'],ctl['horizon'],ctl['input_weight'],ctl['input_limit'])==(.02,80,1e-6,5.)
            assert ctl['sampling']['measurement_delay_s']==case['config']['conditions']['measurement_delay_s']
            assert ctl['action_cost']=='startup_L2_then_fixed_plus_first_move_L1'
            assert ctl['move_weight']==ctl['startup_move_weight']==.0003
            assert ctl['likelihood_schedule']=='position_with_initial_onset_interval'
            path = folder.parent/r['trace_file']
            raw = rows(path)
            log = rows(path.with_name('observer.csv'))
            assert len(raw)==len(log)+1
            assert r['estimated_mass']==float(log[-1]['estimated_mass'])
            for k,(a,b) in enumerate(zip(raw,log)):
                assert float(a['applied_input'])==float(a['requested_input'])==float(b['requested_input'])
                assert a['action_taken']==a['transition_completed']=='True'
                assert abs(float(a['time_s'])-k*.02)<1e-10 and abs(float(a['interval_s'])-.02)<1e-10
                assert float(b['projected_gradient'])==float(b['first_move_KKT_residual'])
                assert float(b['effective_active_weight'])==float(b['effective_quiet_weight'])==.0003
            steps+=len(log)
            events,count = schedule(r,log,raw)
            active_steps += count
            active_cases += int(count>0)
            for k in sorted(set(GAPS).union(events)):
                gaps.append(reserve.first_move_gap(log,k,ctl))
            extra = set(events)
            if folder.name=='diagnosis' and case['config']['disturbance']['amplitude']:
                extra.update([354,359,369,370,372,373,396,400])
            if extra:
                p = read(path.with_name('input.json'))
                system = physical(r['estimated_mass'],.02)
                u = [float(v['applied_input']) for v in raw[:-1]]+[0.]
                nominal = dlsim(system,u,x0=[0.,0.])[1]
                step = dlsim(system,np.ones(len(u)),x0=[0.,0.])[1]
                for k in sorted(extra):
                    errors.append(repair.replay_posterior(k,ctl,p,raw,log,nominal,step))
        result = repair.audit_chunk(folder,chunk)
    assert result['schedule_steps']==steps and result['max_sampled_epigraph_KKT']<=1e-7
    result.update(guard_active_steps=active_steps,guard_active_cases=active_cases,
                  extra_posterior_checks=len(errors),max_extra_posterior_error=max(errors,default=0.),
                  extra_gap_checks=len(gaps),max_gap_bound=max(gaps),
                  gaps_above_1e_minus_7=sum(v>1e-7 for v in gaps))
    return result


def audit(folder,workers):
    assert sys.version_info[:3]==(3,9,13)
    target = folder/'independent-raw-audit.json'
    modules = (seven,six,reserve,persistence,repair,repair.replay,repair.convex)
    sources = {p.name:sha(p) for p in map(Path,[__file__]+[m.__file__ for m in modules])}
    if target.exists():
        result = read(target)
        assert result['passed'] and result['audit_sha256']==sources
        for name,value in result.pop('files_sha256').items():
            assert sha(folder.parent/name)==value
        return result
    manifest = {folder.name+'/'+name:sha(folder/name) for name in ('plan.json','results.json')}
    chunks = repair.partition(folder,workers)
    result = {}
    with ProcessPoolExecutor(max_workers=len(chunks)) as pool:
        tasks = [pool.submit(audit_chunk,folder,chunk) for chunk in chunks]
        for task in tasks:
            part = task.result()
            hashes = part.pop('files_sha256')
            assert not manifest.keys() & hashes.keys()
            manifest.update(hashes)
            for key,value in part.items():
                if key in ('scope','passed'):
                    result[key] = value
                elif key.startswith('max_'):
                    result[key] = max(result.get(key,0.),value)
                else:
                    result[key] = result.get(key,0)+value
    assert result['records']==sum(map(len,chunks))
    for name in ('plan.json','results.json'):
        assert sha(folder/name)==manifest[folder.name+'/'+name]
    result.update(python=sys.version.split()[0],audit_sha256=sources,gap_samples=list(GAPS))
    result['scope'] += '. All residual guards, prior changes, width windows, priors and release decisions, posterior checks at transitions and additional diagnostic cost gaps.'
    with target.open('x',encoding='utf-8') as f:
        json.dump(dict(result,files_sha256=manifest),f,indent=2,allow_nan=False)
    return result


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folders',nargs='+',type=Path)
    parser.add_argument('--workers',type=int,default=6)
    args = parser.parse_args()
    for phase in args.folders:
        r=audit(phase.resolve(),args.workers)
        print(phase,{k:r[k] for k in ('records','passed','max_physical_error','max_sampled_epigraph_KKT','max_extra_posterior_error','max_gap_bound')},flush=True)
