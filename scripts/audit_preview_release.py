"""Independent sixth-group replay. Use isolated Python 3.9, no controller imports."""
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

OLD = Path(__file__).resolve().parents[1]/'outputs/preview-repair-05'
GAPS = (369, 380, 390, 396, 406, 420)


def offset(j, row, ctl):
    if row.get('reserve_active')!='True' or row.get('withdrawn')=='True':
        return 0.
    if row.get('release_eligible')=='True' and ctl['plateau_m']:
        distance = max(358-j, j-406, 0)
        value = ctl['plateau_m']*math.cos(math.pi*distance/64)**2 if distance<32 else 0.
    else:
        value = reserve.reserve(ctl,j)
    return value + (.06 if row.get('early_prompt')=='True' else 0.)


def horizon(row,ctl):
    k = int(row['sample_index'])
    return np.array([offset(j,row,ctl) for j in range(k+1,k+81)])


def schedule(r,log):
    ctl = r['controller']
    cid = r['candidate_id']
    expected = reserve.BASE_PARAMETERS.copy()
    if cid!=20:
        expected.update(reserve_peak_m=.014)
        assert (ctl['reserve_half_span_s'],ctl['reserve_decision_sample'],ctl['latest_onset_s'])==(.32,294,7.8)
        assert (ctl['reserve_confirmation_samples'],ctl['reserve_confirmation_force'])==(10,.75)
    if cid in (20,22):
        assert ctl['type']==('PreviewPersistenceMPC' if cid==20 else 'PreviewOnsetReserveMPC')
        assert r['parameters']==expected
        if cid==22:
            reserve.check_schedule(log,ctl,dict(conditions=ctl['sampling']))
        return []
    assert 24<=cid<=31 and ctl['type']=='PreviewReleaseMPC'
    expected.update(early_response=cid in (24,26,30,31),cancel_reserve=cid not in (24,27),
                    plateau_m=0. if cid<27 else (.020 if cid in (29,31) else .014))
    assert expected==r['parameters']
    assert (ctl['release_delay_samples'],ctl['release_max_estimated_mass'],ctl['early_force_threshold'],
            ctl['early_min_quiet'],ctl['early_increment_m'],ctl['withdrawal_samples'],
            ctl['withdrawal_force'])==(5,.8,-.1,.25,.06,10,-.75)
    forces = []
    confirmed = active = withdrawn = False
    event_samples = []
    for k,v in enumerate(log):
        if k==294:
            active = not confirmed
        assert v['reserve_active']==str(active) and v['reserve_confirmed_before']==str(confirmed)
        enabled = active and float(v['estimated_mass'])<=.8 and ctl['sampling']['measurement_delay_s']==.10
        force = float(v['estimated_disturbance'])
        forces.append(force)
        last = forces[-10:]
        confirmed |= len(last)==10 and min(map(abs,last))>=.75
        count = next((i for i,d in enumerate(reversed(last)) if d>-.75),len(last))
        if enabled and expected['cancel_reserve'] and count==10 and not withdrawn:
            event_samples.append(k)
            withdrawn = True
        prompt = (enabled and expected['early_response'] and k<=422 and not confirmed
                  and force<=-.1 and float(v['posterior_quiet'])>=.25)
        if prompt:
            event_samples.append(k)
        assert (v['release_eligible'],v['withdrawn'],v['early_prompt'],int(v['negative_run']))==(
                str(enabled),str(withdrawn),str(prompt),count),k
        extra = offset(k,v,ctl)
        assert abs(float(v['reserve_extra_m'])-extra)<1e-12
        assert abs(float(v['effective_target'])-extra-(.504 if k>=25 else 0.))<1e-12
    return event_samples


def audit_chunk(folder,chunk):
    gaps,errors = [],[]
    steps = 0
    with patch.object(reserve,'future_extra',horizon), \
            patch.object(repair,'duration_prior',persistence.duration_prior), \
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
            persistence.check_persistence(log,ctl)
            events = schedule(r,log)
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
    result.update(extra_posterior_checks=len(errors),max_extra_posterior_error=max(errors,default=0.),
                  extra_gap_checks=len(gaps),max_gap_bound=max(gaps),
                  gaps_above_1e_minus_7=sum(v>1e-7 for v in gaps))
    return result


def audit(folder,workers):
    target = folder/'independent-raw-audit.json'
    modules = (reserve,persistence,repair,repair.replay,repair.convex)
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
    result['scope'] += '. All release decisions, posterior checks at triggers and additional diagnostic cost gaps.'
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
