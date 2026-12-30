"""Independent seventh-group replay. Use isolated Python 3.9, no controller imports."""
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

GAPS = (369,380,390,396,399,400,406,420)
horizon = six.horizon


def duration_prior(ctl,row):
    if 'lead_delays' in ctl and row['width_anchor_before']:
        age = int(row['sample_index'])-int(row['width_anchor_before'])
        if 30-5*ctl['lead_delays']<=age<=35 and int(row['strong_run_before'])<45:
            return ctl['window_log_odds']
    return persistence.duration_prior(ctl,row)


def schedule(r,log):
    """Reconstruct the first confirmed run and the two past-only clocks."""
    cid,ctl = r['candidate_id'],r['controller']
    if cid==29:
        persistence.check_persistence(log,ctl)
        return six.schedule(r,log),0
    assert 32<=cid<=39 and ctl['type']=='PreviewWidthWindowMPC'
    q = 2 if cid<=35 else 1
    tilt = [1.,0.,-2.,-5.][cid%4]
    assert (ctl['width_minimum_samples'],ctl['width_threshold_N'],ctl['width_confirm'],
            ctl['width_delay_samples'],ctl['width_estimated_mass_max'])==(30,-1.25,10,5,.8)
    params = r['parameters'].copy()
    assert (params.pop('lead_delays'),params.pop('window_log_odds'))==(q,tilt)
    # Check inherited reserve and withdrawal independently, on this run's force estimates.
    inherited = dict(r,candidate_id=29,controller=dict(ctl,type='PreviewReleaseMPC'),parameters=params)
    events = six.schedule(inherited,log)
    recent,active = [],[]
    b = None
    n = 0
    lag5 = ctl['sampling']['measurement_delay_s']==.10
    for k,v in enumerate(log):
        assert int(v['strong_run_before'])==n
        assert v['width_anchor_before']==('' if b is None else str(b))
        assert int(v['width_count_before'])==len(recent)
        light = float(v['estimated_mass'])<=.8
        on = b is not None and b+30-5*q<=k<=b+35 and n<45
        assert v['width_window_active']==str(on)
        if on:
            assert light and lag5 and v['mass_frozen']=='True'
            active.append(k)
        want = tilt if on else (4. if light and n<45 else 8.)
        assert float(v['duration_log_odds_used'])==want
        force = float(v['estimated_disturbance'])
        assert math.isfinite(force)
        if n<45:
            n = n+1 if abs(force)>=1. else 0
        if b is None:
            if force<=-1.25 and light and lag5:
                recent.append(k)
            else:
                recent.clear()
            if len(recent)==10:
                b = recent[0]
                events.append(k)
    if active:
        events += [active[0],active[len(active)//2],active[-1],min(active[-1]+1,len(log)-1)]
    return events,len(active)


def audit_chunk(folder,chunk):
    gaps,errors = [],[]
    steps = active_steps = active_cases = 0
    with patch.object(reserve,'future_extra',horizon), \
            patch.object(repair,'duration_prior',duration_prior), \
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
            events,count = schedule(r,log)
            active_steps += count
            active_cases += int(count>0)
            for k in sorted(set(GAPS).union(events)):
                gaps.append(reserve.first_move_gap(log,k,ctl))
            extra = set(events)
            if folder.name=='diagnosis' and case['config']['disturbance']['amplitude']:
                extra.update([369,370,396,397,399])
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
    result.update(width_active_steps=active_steps,width_active_cases=active_cases,
                  extra_posterior_checks=len(errors),max_extra_posterior_error=max(errors,default=0.),
                  extra_gap_checks=len(gaps),max_gap_bound=max(gaps),
                  gaps_above_1e_minus_7=sum(v>1e-7 for v in gaps))
    return result


def audit(folder,workers):
    assert sys.version_info[:3]==(3,9,13)
    target = folder/'independent-raw-audit.json'
    modules = (six,reserve,persistence,repair,repair.replay,repair.convex)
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
    result['scope'] += '. All width windows, priors and release decisions, posterior checks at transitions and additional diagnostic cost gaps.'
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
        print(phase,audit(phase.resolve(),args.workers),flush=True)
