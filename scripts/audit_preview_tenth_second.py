"""Independent raw physics, metrics, causal prefixes and sampled QP replay; no product imports."""
import csv,hashlib,json,math,random
from functools import lru_cache
from pathlib import Path
import numpy as np
from scipy.signal import cont2discrete,dlsim
from scipy.linalg import toeplitz,cholesky,solve_triangular,solve_discrete_are
from scipy.optimize import lsq_linear
from check_compensation_evidence import Oracle
from audit_preview_convex import control_epigraph,force_estimator_replay,posterior_replay,first_move_epigraph
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'outputs/preview-tenth-second-2026-11-03'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def identity(v):
    def normalize(x):
        if type(x) in (int,float):return float(x)
        if isinstance(x,dict):return {k:normalize(a) for k,a in x.items()}
        if isinstance(x,list):return [normalize(a) for a in x]
        return x
    return hashlib.sha256(json.dumps(normalize(v),sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def rows(p):
    with p.open(encoding='utf-8') as f:return list(csv.DictReader(f))
@lru_cache(maxsize=256)
def physical(mass,dt):
    return cont2discrete((np.array([[0.,1.],[-4/mass,-.6/mass]]),np.array([[0.],[1/mass]]),np.eye(2),np.zeros((2,1))),dt)
@lru_cache(maxsize=1)
def bank():
    systems=[physical(float(m),.02) for m in np.linspace(.5,1.8,53)]
    return np.array([s[0] for s in systems]),np.array([s[1][:,0] for s in systems])
@lru_cache(maxsize=4)
def kalman_bank(force_sigma):
    ads=[];bds=[];gains=[];c=np.array([[1.,0.,0.]])
    for m in np.linspace(.5,1.8,53):
        system=cont2discrete((np.array([[0.,1.,0.],[-4/m,-.6/m,1/m],[0.,0.,0.]]),np.array([[0.],[1/m],[0.]]),c,np.zeros((1,1))),.02)
        a,b=system[:2];prior=solve_discrete_are(a.T,c.T,np.diag([1e-10,1e-8,force_sigma**2]),np.array([[.005**2]]))
        ads.append(a);bds.append(b[:,0]);gains.append(prior[:,0]/(prior[0,0]+.005**2))
    return np.array(ads),np.array(bds),np.array(gains)
@lru_cache(maxsize=53)
def forecast(mass):
    system=cont2discrete((np.array([[0.,1.,0.],[-4/mass,-.6/mass,1/mass],[0.,0.,0.]]),
        np.array([[0.],[1/mass],[0.]]),np.array([[1.,0.,0.]]),np.zeros((1,1))),.02)
    a,b=system[:2];f=np.array([np.linalg.matrix_power(a,k+1)[0] for k in range(80)])
    h=np.array([(np.linalg.matrix_power(a,k)@b)[0,0] for k in range(80)])
    return f,toeplitz(h,np.r_[h[0],np.zeros(79)])
def direct_window_check(k,ctl,p,raw,log,fit,nominal,step):
    delay=round(p['measurement_delay_s']/.02);sample=k-delay;lo=max(0,sample-round(ctl['history_window_s']/.02)+1)
    events=np.arange(60,511);times=np.arange(lo,sample+1);age=times[:,None]-events[None,:]
    design=step[np.maximum(age,0),0];design[age<0]=0.
    residual=np.array([float(raw[j+delay]['measurement'])-nominal[j,0] for j in times])
    dot=design.T@residual;norm=np.sum(design*design,axis=0);variance=ctl['noise_std']**2
    amp=np.clip(dot/(norm+ctl['ridge']*variance),-2.,2.);ongoing=2*amp*dot-amp**2*norm
    ongoing[(events>390)|(events+120<=sample)]=-np.inf
    starts,ends=np.nonzero((events[:,None]<=390)&(events[None,:]-events[:,None]>=30)&(events[None,:]-events[:,None]<=120))
    difference=design[:,starts]-design[:,ends];length=np.sum(difference*difference,axis=0);projection=dot[starts]-dot[ends]
    amplitudes=np.clip(projection/(length+ctl['ridge']*variance),-2.,2.)
    ended=2*amplitudes*projection-amplitudes**2*length-ctl['end_penalty']*variance;ended[events[ends]>sample]=-np.inf
    best=max(float(max(ongoing)),float(max(ended)));row=fit[k]
    if ctl.get('mixture_estimate'):
        force=np.where((events<=k)&(k<events+120),amp,0.)
        masks=(abs(force)<.05,force>=.05,force<=-.05);expected=[]
        for group,mask in enumerate(masks):
            values=np.where(mask,ongoing,-np.inf);which=int(np.argmax(values));score=float(values[which])
            if not np.isfinite(score) or (group==0 and score<=ctl['start_penalty']*variance):
                expected.append(dict(kind='none',score=0. if group==0 else -np.inf,amplitude=0.))
            else:expected.append(dict(kind='ongoing',score=score,amplitude=float(amp[which])))
        which=int(np.argmax(ended))
        if ended[which]>max(expected[0]['score'],ctl['start_penalty']*variance):expected[0]=dict(kind='ended',score=float(ended[which]),amplitude=float(amplitudes[which]))
        gap=0.
        for name,e in zip(('quiet','positive','negative'),expected):
            assert row[name+'_kind']==e['kind']
            if e['kind']=='none':continue
            a=round(float(row[name+'_onset_s'])/.02)-60;b=round(float(row[name+'_end_s'])/.02)-60
            if e['kind']=='ongoing':score=float(ongoing[a]);value=float(amp[a]);assert b-a==120 and events[b]>sample
            else:
                index=np.flatnonzero((starts==a)&(ends==b));assert len(index)==1
                score=float(ended[index[0]]);value=float(amplitudes[index[0]])
            assert abs(score-float(row[name+'_score']))<1e-9 and abs(value-float(row[name+'_amplitude']))<1e-6
            gap=max(gap,e['score']-score);assert gap<1e-9
        return max(0.,gap)
    if not row['estimated_onset_s']:
        assert best<=ctl['start_penalty']*variance+1e-9
        assert row['fit_kind']=='none';return 0.
    start=round(float(row['estimated_onset_s'])/.02)-60;end=round(float(row['estimated_end_s'])/.02)-60
    if row['fit_kind']=='ongoing':
        assert events[start]+120>sample and end-start==120
        score=float(ongoing[start]);value=float(amp[start])
    else:
        assert row['fit_kind']=='ended' and events[end]<=sample
        which=np.flatnonzero((starts==start)&(ends==end));assert len(which)==1
        score=float(ended[which[0]]);value=float(amplitudes[which[0]])
    gap=max(0.,best-score);assert gap<1e-9
    assert abs(score-float(row['fit_gain']))<1e-9 and abs(value-float(row['estimated_amplitude']))<1e-6
    return gap
def audit(folder):
    target=folder/'independent-raw-audit.json'
    if target.exists():
        old=read(target)
        for name,h in old['files_sha256'].items():assert sha(OUT/name)==h,name
        return {k:v for k,v in old.items() if k!='files_sha256'}
    records=read(folder/'results.json');assert len(records)==read(folder/'plan.json')['expected_runs']
    seen=set();pairs={};maxphys=maxmetric=maxstate=maxqp=maxbaseline=0.;qpchecks=0;rawfiles=[];mhe_checks=0;mhe_gap=0.;kf_error=blend_error=0.;kf_records=0
    epigraph_checks=0;max_epigraph_kkt=0.;force_checks=0;max_force_kkt=max_force_prior=max_force_state=0.
    posterior_checks=0;max_posterior_error=0.
    for r in records:
        path=OUT/r['trace_file'];assert path not in seen;seen.add(path);loc=path.parent
        c=read(loc/'config.json');p=read(loc/'input.json');raw=rows(path);dt=p['dt_s'];delay=round(p['measurement_delay_s']/dt);n=round(p['duration_s']/dt)
        assert sha(path)==r['trace_sha256'] and identity(p)==r['input_sha256']
        assert r['status']=='completed' and len(raw)==n+1 and 0<=delay<=5 and p['input_limit']==5.
        rng=random.Random(c['conditions']['seed'])
        assert all(abs(x-rng.gauss(0,.005))<1e-14 for x in p['noise'])
        u=np.array([float(v['applied_input']) if v['applied_input'] else 0. for v in raw]);y=np.array([float(v['output']) for v in raw])
        assert max(abs(u))<=5+1e-12
        for k,v in enumerate(raw):
            assert float(v['reference'])==p['reference'][k] and float(v['disturbance'])==p['disturbance'][k]
            measurement=y[k-delay]+p['noise'][k-delay] if k>=delay else 0.
            assert abs(float(v['measurement'])-measurement)<1e-11
            if k<n:assert abs(u[k]-np.clip(float(v['requested_input']),-5,5))<1e-12
        phys=dlsim(physical(p['plant']['mass_kg'],dt),u+np.array(p['disturbance']),x0=[0.,0.])[1]
        error=float(np.max(abs(phys[:,0]-y)));maxphys=max(maxphys,error);assert error<1e-8
        window=[v for v in raw if float(v['time_s'])>=.5-1e-12 and float(v['interval_s'])>0]
        span=math.fsum(float(v['interval_s']) for v in window)
        rmse=math.sqrt(math.fsum((float(v['reference'])-float(v['output']))**2*float(v['interval_s']) for v in window)/span)
        tv=math.fsum(abs(float(b['applied_input'])-float(a['applied_input'])) for a,b in zip(window,window[1:]))
        sat=math.fsum(float(v['interval_s']) for v in window if abs(float(v['requested_input'])-float(v['applied_input']))>1e-10)/span
        occupancy=math.fsum(float(v['interval_s']) for v in window if abs(float(v['applied_input']))>=5-1e-8)/span
        for observed,expected in ((rmse,r['metrics']['rmse_rad_s']),(rmse/.5,r['nrmse']),
            (tv,r['metrics']['input_total_variation_V']),(tv/(5*span),r['input_variation_rate']),
            (sat,r['metrics']['saturation_fraction']),(occupancy,r['bound_occupancy'])):
            maxmetric=max(maxmetric,abs(observed-expected));assert math.isclose(observed,expected,rel_tol=1e-10,abs_tol=1e-10)
        if r['method']=='preview':
            ctl=r['controller'];assert not ctl['true_mass_access'] and not ctl['disturbance_preview'] and not ctl.get('true_pulse_information',False)
            assert ctl['reference_values']==p['reference']
            log=rows(loc/'observer.csv');fit=rows(loc/'pulse-fit.csv') if (loc/'pulse-fit.csv').exists() else []
            assert len(log)==n and (not fit or len(fit)==n)
            if 'internal_reference_offset' in ctl:
                assert ctl['external_reference_unchanged'] and ctl['offset_counts_as_tracking_error']
                for k,v in enumerate(log):
                    expected=p['reference'][k]+(ctl['internal_reference_offset'] if k*.02>=.5-1e-12 else 0.)
                    assert abs(float(v['internal_target'])-expected)<1e-12
            if ctl.get('reference_reserve_mode')=='observed_event_then_deadline_fade':
                assert ctl['external_reference_unchanged'] and ctl['offset_counts_as_tracking_error'];seen_event=False
                for k,(v,pulse) in enumerate(zip(log,fit)):
                    if abs(float(pulse['estimated_amplitude']))>=ctl['reserve_amplitude_threshold'] and float(pulse['fit_gain'])>=ctl['reserve_evidence_sigma2']*ctl['noise_std']**2:seen_event=True
                    assert (v['reserve_event_seen']=='True')==seen_event
                    factor=float(np.clip((ctl['reserve_fade_start_s']+ctl['reserve_fade_duration_s']-k*.02)/ctl['reserve_fade_duration_s'],0.,1.)) if k*.02>=.5-1e-12 else 0.
                    expected=p['reference'][k]+(0. if seen_event else ctl['reference_reserve_offset'])*factor
                    assert abs(float(v['internal_target'])-expected)<1e-12
            assert sum(v['solver_success']!='True' for v in log)==r['solver_unsuccessful_steps']
            assert max(float(v['projected_gradient']) for v in log)==r['maximum_projected_gradient']
            if 'move_deadband_fade_start_s' in ctl:
                for k,item in enumerate(log):
                    fade=float(np.clip((k*dt-ctl['move_deadband_fade_start_s'])/ctl['move_deadband_fade_seconds'],0.,1.))
                    expected=(1-fade)*ctl['first_move_l1']+fade*ctl['settled_first_move_l1']
                    assert abs(float(item['first_move_l1_used'])-expected)<1e-14
            if ctl.get('action_cost')=='historical_evidence_blend':
                for item,pulse in zip(log,fit):
                    gain=max(0.,float(pulse['fit_gain']))
                    confidence=gain/(gain+ctl['evidence_scale']*ctl['noise_std']**2)
                    weight=(1-confidence)*ctl['quiet_weight']+confidence*ctl['active_weight']
                    assert abs(weight-float(item['effective_move_weight']))<1e-14
            if ctl.get('action_cost') in ('ongoing_evidence_gate','mass_scheduled_ongoing_evidence_gate','reserve_aware_mass_schedule'):
                for item,pulse in zip(log,fit):
                    gain=max(0.,float(pulse['fit_gain']));threshold=ctl['evidence_threshold']*ctl['noise_std']**2
                    confidence=float(np.clip((abs(float(item['estimated_disturbance']))-.25)/.75,0.,1.))*max(0.,gain-threshold)/(gain+threshold)
                    quiet=ctl['quiet_weight']
                    if ctl['action_cost'] in ('mass_scheduled_ongoing_evidence_gate','reserve_aware_mass_schedule'):
                        assert ctl['mass_schedule_uses_estimate_only']
                        factor=float(np.clip((float(item['estimated_mass'])-.5)/1.3,0.,1.))
                        quiet=ctl['quiet_low']+(ctl['quiet_high']-ctl['quiet_low'])*factor
                        assert abs(quiet-float(item['effective_quiet_weight']))<1e-14
                    active=ctl['active_weight']
                    if ctl['action_cost']=='reserve_aware_mass_schedule':
                        assert ctl['active_cost_uses_estimated_force_only']
                        sign=float(np.clip((float(item['estimated_disturbance'])+.25)/.5,0.,1.))
                        active=ctl['active_weight']+(ctl['positive_active_weight']-ctl['active_weight'])*sign
                        assert abs(active-float(item['effective_active_weight']))<1e-14
                    weight=(1-confidence)*quiet+confidence*active
                    assert abs(confidence-float(item['action_cost_confidence']))<1e-14
                    assert abs(weight-float(item['effective_move_weight']))<1e-14
            if ctl.get('action_cost')=='inertia_normalized_reserve_schedule':
                assert ctl['uses_estimated_mass_only']
                for item,pulse in zip(log,fit):
                    quiet=ctl['quiet_base']*(.5/float(item['estimated_mass']))**ctl['mass_power']
                    gain=max(0.,float(pulse['fit_gain']));threshold=ctl['evidence_threshold']*ctl['noise_std']**2
                    confidence=float(np.clip((abs(float(item['estimated_disturbance']))-.25)/.75,0.,1.))*max(0.,gain-threshold)/(gain+threshold)
                    sign=float(np.clip((float(item['estimated_disturbance'])+.25)/.5,0.,1.))
                    active=quiet*(ctl['negative_ratio']+(ctl['positive_ratio']-ctl['negative_ratio'])*sign)
                    weight=(1-confidence)*quiet+confidence*active
                    assert max(abs(quiet-float(item['effective_quiet_weight'])),abs(active-float(item['effective_active_weight'])),
                        abs(confidence-float(item['action_cost_confidence'])),abs(weight-float(item['effective_move_weight'])))<1e-14
            if ctl.get('action_cost')=='inertia_normalized_posterior':
                assert ctl['uses_estimated_mass_only']
                for item in log:
                    expected=max(ctl['minimum_move_weight'],ctl['quiet_base']*(.5/float(item['estimated_mass']))**ctl['mass_power'])
                    assert abs(expected-float(item['effective_move_weight']))<1e-14
            if ctl.get('action_cost')=='estimated_excursion_continuous_schedule':
                assert ctl['uses_estimated_mass_and_state_only']
                for k,item in enumerate(log):
                    quiet=max(ctl['quiet_floor'],ctl['quiet_base']*(.5/float(item['estimated_mass']))**ctl['mass_power'])
                    active=max(ctl['active_floor'],ctl['active_ratio']*quiet)
                    excursion=abs(p['reference'][k]-float(item['estimated_output'])-ctl['excursion_horizon_s']*float(item['estimated_velocity']))
                    gate=float(np.clip((excursion-ctl['excursion_deadband_m'])/ctl['excursion_span_m'],0.,1.))
                    weight=(1-gate)*quiet+gate*active
                    assert max(abs(quiet-float(item['effective_quiet_weight'])),abs(active-float(item['effective_active_weight'])),
                        abs(excursion-float(item['estimated_excursion'])),abs(gate-float(item['excursion_gate'])),abs(weight-float(item['effective_move_weight'])))<1e-14
            if ctl.get('post_mpc_command_smoothing'):
                for k,item in enumerate(log):
                    error=abs(float(item['internal_target'])-float(item['estimated_output']))
                    weight=float(np.clip((error-ctl['smoothing_deadband_m'])/ctl['smoothing_transition_m'],0.,1.))
                    alpha=1. if k*dt<ctl['smoothing_start_s']-1e-12 else (1-weight)*ctl['quiet_alpha']+weight*ctl['fast_alpha']
                    previous=u[k-1] if k else 0.
                    requested=previous+alpha*(float(item['raw_mpc_command'])-previous)
                    assert abs(alpha-float(item['command_smoothing_alpha']))<1e-12
                    assert abs(requested-float(raw[k]['requested_input']))<1e-12
            a,b=bank();z=np.zeros((53,2));pred=[]
            for k in range(46):pred.append(z.copy());z=np.einsum('nij,nj->ni',a,z)+b*u[k]
            sse=np.zeros(53);index=26
            for k in range(46):
                if k>=delay:
                    sample=k-delay;sse+=(float(raw[k]['measurement'])-pred[sample][:,0])**2
                    if sample*dt>=.08-1e-12:index=int(np.argmin(sse))
                assert abs(float(log[k]['estimated_mass'])-np.linspace(.5,1.8,53)[index])<1e-10
                if fit:
                    assert abs(float(log[k].get('unmixed_output',log[k]['estimated_output']))-pred[k][index,0])<1e-9
                    assert abs(float(log[k].get('unmixed_velocity',log[k]['estimated_velocity']))-pred[k][index,1])<1e-9
            mass=float(log[45]['estimated_mass']);assert all(float(v['estimated_mass'])==mass for v in log[46:])
            nominal=dlsim(physical(mass,dt),u,x0=[0.,0.])[1];step=dlsim(physical(mass,dt),np.ones(n+1),x0=[0.,0.])[1]
            if ctl.get('estimator')=='bounded_force_total_variation_MHE':
                evidence=force_estimator_replay(ctl,log,raw,u,delay,kalman_bank(ctl['force_sigma']))
                force_checks+=evidence['sampled_force_MHE_QPs'];max_force_kkt=max(max_force_kkt,evidence['max_sampled_force_MHE_KKT'])
                max_force_prior=max(max_force_prior,evidence['max_prior_error']);max_force_state=max(max_force_state,evidence['max_state_error'])
            elif ctl.get('estimator')=='finite_pulse_amplitude_integrated_model_average':
                if ctl.get('likelihood_schedule') in ('mean_of_five_arrived_residuals','position_and_standardized_residual_trend','position_with_initial_onset_interval'):
                    model_states=np.zeros((53,2));history=[]
                    count=ctl.get('trend_samples',5)
                    trend_weights=np.arange(count)-(count-1)/2;trend_weights=trend_weights/np.linalg.norm(trend_weights)
                    for k,item in enumerate(log):
                        history.append(model_states[:,0].copy())
                        j=k-delay;index=round((float(item['estimated_mass'])-.5)/.025)
                        observed=[float(raw[l+delay]['measurement'])-history[l][index] for l in range(j-count+1,j+1)] if j>=count-1 else []
                        evidence=abs(math.fsum(observed[-5:])/5)
                        gate=np.clip((evidence-.004)/ctl['evidence_scale'],0.,1.)
                        if 'trend_samples' in ctl:
                            trend=abs(float(np.dot(observed,trend_weights)))/.005 if observed else 0.
                            assert abs(trend-float(item['standardized_residual_trend']))<1e-8
                            gate=max(gate,np.clip((trend-ctl['trend_threshold'])/ctl['trend_span'],0.,1.))
                        if 'initial_observation_s' in ctl:
                            start=ctl['onset_range_start_s']+ctl['initial_observation_s']
                            onset_gate=float(np.clip(1-(j*dt-start)/ctl['initial_observation_fade_s'],0.,1.))
                            assert abs(onset_gate-float(item['initial_observation_gate']))<1e-12
                            gate=max(gate,onset_gate)
                        power=ctl['quiet_power']+(2-ctl['quiet_power'])*gate
                        assert abs(evidence-float(item['averaged_residual']))<1e-8
                        assert abs(power-float(item['likelihood_power_used']))<1e-6
                        model_states=np.einsum('nij,nj->ni',a,model_states)+b*u[k]
                for k in (0,25,59,65,71,90,135,300,599):
                    if log[k]['model_average_active']=='True':
                        error=posterior_replay(k,ctl,p,raw,log,nominal,step);max_posterior_error=max(max_posterior_error,error);posterior_checks+=1
            elif not fit or ctl.get('state_fusion')=='MHE_force_with_continuous_KF_position_velocity':
                ads,bds,gains=kalman_bank(ctl['force_sigma']);z=np.zeros((53,3));blend=ctl.get('innovation_blend',1.)
                for k,row in enumerate(log):
                    index=round((float(row['estimated_mass'])-.5)/.025)
                    if k>=delay:
                        post=z+gains*(float(raw[k]['measurement'])-z[:,0])[:,None]
                        current=np.linalg.matrix_power(ads[index],delay)@post[index]
                        for j in range(delay):current+=np.linalg.matrix_power(ads[index],delay-1-j)@bds[index]*u[k-delay+j]
                    else:post=z.copy();current=np.r_[pred[k][index],0.]
                    if fit:error=max(abs(current[0]-float(row['kalman_output'])),abs(current[1]-float(row['kalman_velocity'])))
                    else:error=max(abs(current[j]-float(row[key])) for j,key in enumerate(('estimated_output','estimated_velocity','estimated_disturbance')))
                    kf_error=max(kf_error,error);assert error<1e-7
                    if fit:
                        for coord,key in enumerate(('output','velocity')):
                            expected=(1-blend)*float(row['unmixed_'+key])+blend*current[coord]
                            error=abs(expected-float(row['estimated_'+key]));blend_error=max(blend_error,error);assert error<1e-7
                    if k>=delay:z=np.einsum('nij,nj->ni',ads,post)+bds*(u[k-delay] if delay else u[k])
                kf_records+=1
            if ctl.get('expired_ongoing_hypotheses_excluded'):
                for k,row in enumerate(fit):
                    if row.get('fit_kind')=='ongoing':assert round(float(row['estimated_end_s'])/dt)>k-delay
                if r['case_index'] in (0,13,25,72,138,155,218,235):
                    for k in (70,95,170,300,395,399,400,403,420,535):
                        mhe_gap=max(mhe_gap,direct_window_check(k,ctl,p,raw,log,fit,nominal,step));mhe_checks+=1
            for k in (range(46,n) if fit else []):
                state=nominal[k].copy();d=0.;v=fit[k]
                if ctl.get('mixture_estimate'):
                    weights=[];logits=[];scores=[]
                    for group,name in enumerate(('quiet','positive','negative')):
                        weight=float(v[name+'_weight']);weights.append(weight);kind=v[name+'_kind']
                        amp=float(v[name+'_amplitude']);assert -2-1e-12<=amp<=2+1e-12 and 0<=weight<=1
                        score=float(v[name+'_score']) if v[name+'_score'] else -np.inf;scores.append(score)
                        adjusted=0. if group==0 and kind=='none' else score-ctl['start_penalty']*ctl['noise_std']**2
                        logits.append(adjusted/(ctl['mixture_temperature']*ctl['noise_std']**2)+(0. if group==0 else math.log(ctl['active_hypothesis_weight'])))
                        if v[name+'_onset_s']:
                            start=round(float(v[name+'_onset_s'])/dt);end=round(float(v[name+'_end_s'])/dt)
                            assert 60<=start<=390 and 30<=end-start<=120
                            if kind=='ongoing':assert end-start==120 and end>k-delay
                            else:assert kind=='ended' and end<=k-delay
                            if k>=start:state+=weight*amp*step[k-start]
                            if k>=end:state-=weight*amp*step[k-end]
                            if start<=k<end:d+=weight*amp
                    assert abs(sum(weights)-1)<1e-12
                    expected=np.exp(np.array(logits)-max(logits));expected/=sum(expected)
                    assert max(abs(expected-np.array(weights)))<1e-12
                    assert abs(float(v['fit_gain'])-max(0.,max(scores)))<1e-10
                elif v['estimated_onset_s']:
                    start=round(float(v['estimated_onset_s'])/dt);end=round(float(v['estimated_end_s'])/dt);amp=float(v['estimated_amplitude'])
                    if k>=start:state+=amp*step[k-start]
                    if k>=end:state-=amp*step[k-end]
                    if start<=k<end:d=amp
                error=max(abs(state[0]-float(log[k].get('unmixed_output',log[k]['estimated_output']))),abs(state[1]-float(log[k].get('unmixed_velocity',log[k]['estimated_velocity']))),abs(d-float(log[k]['estimated_disturbance'])))
                maxstate=max(maxstate,error);assert error<1e-7
            for k in (0,25,59,65,71,90,135,300,599):
                row=log[k];f,g=forecast(float(row['estimated_mass']));state=np.array([float(row[t]) for t in ('estimated_output','estimated_velocity','estimated_disturbance')])
                future=k+np.arange(1,81);reference=np.array(p['reference'])[np.minimum(future,n)];q=(future*.02>=.5-1e-12).astype(float)
                reference=reference+np.where(future*.02>=.5-1e-12,ctl.get('internal_reference_offset',0.),0.)
                if ctl.get('reference_reserve_mode')=='observed_event_then_deadline_fade':
                    factor=np.clip((ctl['reserve_fade_start_s']+ctl['reserve_fade_duration_s']-future*.02)/ctl['reserve_fade_duration_s'],0.,1.)*(future*.02>=.5-1e-12)
                    reference=reference+(0. if row['reserve_event_seen']=='True' else ctl['reference_reserve_offset'])*factor
                diff=np.eye(80)-np.eye(80,k=-1);target_u=np.r_[u[k-1] if k else 0.,np.zeros(79)]
                weight=float(row.get('effective_move_weight',ctl['move_weight']))
                h=g.T@(q[:,None]*g)+weight*(diff.T@diff)+ctl['input_weight']*np.eye(80)
                linear=g.T@(q*(f@state-reference))-weight*diff.T@target_u-ctl['input_weight']*(4*reference-state[2])
                if ctl.get('first_move_epigraph'):
                    residual=first_move_epigraph(row,ctl,h,linear,target_u[0],float(raw[k]['requested_input']))
                    if residual is not None:epigraph_checks+=1;max_epigraph_kkt=max(max_epigraph_kkt,residual)
                    continue
                if ctl.get('l1_mpc'):
                    residual=control_epigraph(row,ctl,h,linear,diff,target_u,float(raw[k]['requested_input']))
                    if residual is not None:epigraph_checks+=1;max_epigraph_kkt=max(max_epigraph_kkt,residual)
                    continue
                chol=cholesky(h,lower=True);rhs=solve_triangular(chol,-linear,lower=True)
                solution=lsq_linear(chol.T,rhs,bounds=(-5,5),method='bvls',tol=1e-9,max_iter=200)
                request=float(row['raw_mpc_command']) if ctl.get('post_mpc_command_smoothing') else float(raw[k]['requested_input'])
                error=abs(float(solution.x[0])-request);maxqp=max(maxqp,error);qpchecks+=1
                assert solution.success and error<1e-6,(path,k,error)
            key=(r['candidate_id'],p['plant']['mass_kg'],delay,c['conditions']['seed'])
            pairs.setdefault(key,[]).append((c['disturbance'],raw))
        else:
            ctl={k:v for k,v in r['controller'].items() if k not in ('type','sampling','params_recorded')};oracle=Oracle(ctl,dt,delay)
            for k,v in enumerate(raw[:-1]):
                request=oracle.request(float(v['reference']),float(v['measurement']));delta=abs(request-float(v['requested_input']));maxbaseline=max(maxbaseline,delta);assert delta<1e-7
                oracle.requested=float(v['requested_input']);oracle.commit(u[k])
        passed=(rmse/.5<=.05 and tv/(5*span)<=2. and sat<=.1 and r['solver_unsuccessful_steps']==0 and r['maximum_projected_gradient']<=1e-7)
        assert passed==r['passed']
        tail=max(abs(float(v['reference'])-float(v['output'])) for v in raw if float(v['time_s'])>=p['duration_s']-10-1e-12)
        assert abs(tail-r['tail_max_error'])<1e-12 and (tail<=.01)==r['long_recovery_passed']
        rawfiles.extend(p for p in loc.iterdir() if p.is_file())
    causal=0
    for common,cases in pairs.items():
        for i,(a,araw) in enumerate(cases):
            for b,braw in cases[:i]:
                if a==b:continue
                first=min(a['start_s'],b['start_s'])
                if a['amplitude']==b['amplitude'] and a['start_s']==b['start_s']:
                    first+=min(a['pulse_width_s'],b['pulse_width_s'])
                delay=common[2]*.02
                for x,y in zip(araw,braw):
                    if float(x['time_s'])<first+delay+.02-1e-12:assert x['requested_input']==y['requested_input']
                causal+=1
    rawfiles.extend((folder/'results.json',folder/'plan.json'))
    result=dict(passed=True,records=len(records),max_physical_error=maxphys,max_metric_error=maxmetric,
        max_estimated_state_error=maxstate,max_sampled_QP_input_error=maxqp,sampled_QP_checks=qpchecks,
        max_baseline_recursion_error=maxbaseline,causal_prefix_pairs=causal,
        direct_MHE_decision_checks=mhe_checks,max_direct_MHE_score_gap=mhe_gap,
        complete_KF_replay_records=kf_records,max_KF_replay_error=kf_error,max_state_blend_error=blend_error,
        sampled_epigraph_QPs=epigraph_checks,max_sampled_epigraph_KKT=max_epigraph_kkt,
        sampled_force_MHE_QPs=force_checks,max_sampled_force_MHE_KKT=max_force_kkt,
        max_force_MHE_arrival_prior_error=max_force_prior,max_force_MHE_state_propagation_error=max_force_state,
        sampled_posterior_state_checks=posterior_checks,max_sampled_posterior_state_error=max_posterior_error,
        files_sha256={p.relative_to(OUT).as_posix():sha(p) for p in sorted(set(rawfiles))},
        scope='Independent physics, metrics, input/noise/delay, model selection, estimate kinematics, sampled QPs and causal prefixes; not all MHE decisions or a stability proof')
    target.write_text(json.dumps(result,indent=2),encoding='utf-8')
    return {k:v for k,v in result.items() if k!='files_sha256'}
def main():
    reports=[]
    for path in sorted(OUT.rglob('results.json')):
        folder=path.parent
        if (folder/'summary.json').exists():
            report=audit(folder);reports.append(report);print(folder.relative_to(OUT),json.dumps(report),flush=True)
    print('TOTAL',sum(r['records'] for r in reports),flush=True)
if __name__=='__main__':main()
