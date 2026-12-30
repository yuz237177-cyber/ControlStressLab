"""Independent convex problem reconstruction. Uses NumPy/SciPy, no controller imports."""
import json
from functools import lru_cache
import numpy as np
from scipy.signal import cont2discrete
from scipy.linalg import solve_discrete_are,toeplitz
from scipy.special import log_ndtr,logsumexp

def posterior_replay(k,ctl,p,raw,log,nominal,step):
    """Direct window design, not the controller's prefix sums or pulse dictionary."""
    row=log[k];delay=round(p['measurement_delay_s']/.02);end=k-delay
    if row['model_average_active']!='True':return 0.
    lo=max(0,end-round(ctl['history_window_s']/.02)+1);times=np.arange(lo,end+1);events=np.arange(60,511)
    age=times[:,None]-events[None,:];design=np.where(age>=0,step[np.maximum(age,0),0],0.)
    start=np.repeat(np.arange(60,391),91);finish=start+np.tile(np.arange(30,121),331)
    pulse=design[:,start-60]-design[:,finish-60]
    residual=np.array([float(raw[j+delay]['measurement'])-nominal[j,0] for j in times])
    power=float(row.get('likelihood_power_used',ctl.get('likelihood_power',1.)))
    norm=np.sum(pulse*pulse,axis=0);dot=pulse.T@residual;variance=.005**2/power
    if 'likelihood_power' in ctl:
        assert ctl['physical_noise_unchanged'] and not ctl['posterior_weights_calibrated']
        if not ctl.get('likelihood_schedule'):assert ctl['working_likelihood_variance']==variance
    denominator=norm+variance*.25;mu=dot/denominator;sigma=np.sqrt(variance/denominator)
    lower=(-2-mu)/sigma;upper=(2-mu)/sigma
    x=np.where(lower>0,log_ndtr(-lower),log_ndtr(upper));y=np.where(lower>0,log_ndtr(-upper),log_ndtr(lower))
    logmass=x+np.log(-np.expm1(np.minimum(y-x,0.)))
    prior=float(log_ndtr(1)+np.log(-np.expm1(log_ndtr(-1)-log_ndtr(1))))
    factors=dot**2/(2*variance*denominator)-np.log1p(4*norm/variance)/2+logmass-prior
    means=np.clip(mu+sigma*(np.exp(-lower**2/2-np.log(2*np.pi)/2-logmass)-np.exp(-upper**2/2-np.log(2*np.pi)/2-logmass)),-2,2)
    prior=ctl.get('duration_log_odds',0.)*((finish-start)*.02-.6)/1.8
    lw=factors+prior+np.log1p(-ctl['no_pulse_prior'])-logsumexp(prior)
    evidence=float(logsumexp(np.r_[np.log(ctl['no_pulse_prior']),lw]))
    weights=np.exp(lw-evidence);quiet=float(np.exp(np.log(ctl['no_pulse_prior'])-evidence));contribution=weights*means
    hold=ctl.get('delay_force_prediction')=='hold_last_observed_force'
    evaluation=end if hold else k
    first=np.where((evaluation>=start)[:,None],step[np.maximum(evaluation-start,0)],0.)
    last=np.where((evaluation>=finish)[:,None],step[np.maximum(evaluation-finish,0)],0.)
    correction=contribution@(first-last)
    force=float(contribution@((evaluation>=start)&(evaluation<finish)))
    if hold:
        a,b,*_=force_window(float(row['estimated_mass']),5,ctl['force_sigma'])
        cutoff=round(ctl['latest_possible_force_end_s']/.02)
        for j in range(end,k):correction=a@correction+b*(force if j<cutoff else 0.)
        if k>=cutoff:force=0.
    if row.get('pulse_anchor_start'):
        onset=int(row['pulse_anchor_start']);amplitude=float(row['pulse_anchor_amplitude'])
        finish=onset+120
        assert 60<=onset<=min(end,390) and end<finish and 1.25<=abs(amplitude)<=2.
        correction=amplitude*step[k-onset]
        if k>=finish:correction-=amplitude*step[k-finish]
        force=amplitude if k<finish else 0.
    state=nominal[k]+correction
    entropy=-float(weights@np.log(np.maximum(weights,1e-300)))-quiet*np.log(max(quiet,1e-300))
    expected=np.r_[state,force];error=max(abs(expected[j]-float(row[t])) for j,t in enumerate(('estimated_output','estimated_velocity','estimated_disturbance')))
    assert error<1e-6
    assert max(abs(quiet-float(row['posterior_quiet'])),abs(max(max(weights),quiet)-float(row['posterior_max'])),abs(entropy-float(row['posterior_entropy'])),abs(evidence-float(row['posterior_log_evidence'])))<1e-5
    return error

def control_epigraph(row,ctl,h,linear,diff,target,request):
    if not row.get('epigraph_primal'):return None
    n=len(target);x=np.array(json.loads(row['epigraph_primal']));z=np.array(json.loads(row['epigraph_dual']))
    assert len(x)==2*n and len(z)==3*n
    p=np.zeros((2*n,2*n));p[:n,:n]=h+h.T;q=np.r_[2*linear,np.full(n,ctl['l1_weight'])]
    matrix=np.block([[np.eye(n),np.zeros((n,n))],[diff,-np.eye(n)],[-diff,-np.eye(n)]])
    upper=np.r_[np.full(n,5.),target,-target];values=matrix@x
    kkt=max(0.,float(max(values-upper)),float(max(-5-values[:n])),float(max(-z[n:])),
        float(max(abs(p@x+q+matrix.T@z))),float(max(abs(np.maximum(z,0)*(values-upper)))),
        float(max(abs(np.minimum(z[:n],0)*(values[:n]+5)))))
    assert abs(float(np.clip(x[0],-5,5))-request)<1e-12
    assert abs(kkt-float(row['epigraph_KKT_residual']))<1e-7,(kkt,row['epigraph_KKT_residual'])
    if row['solver_success']=='True':assert kkt<=1.01e-7
    return kkt

def first_move_epigraph(row,ctl,h,linear,last_u,request):
    if not row.get('first_move_primal'):return None
    n=len(linear);x=np.array(json.loads(row['first_move_primal']));z=np.array(json.loads(row['first_move_dual']))
    assert len(x)==n+1 and len(z)==2*n+2
    p=np.zeros((n+1,n+1));p[:n,:n]=h+h.T;q=np.r_[2*linear,float(row.get('first_move_l1_used',ctl['first_move_l1']))]
    matrix=np.zeros((2*n+2,n+1));matrix[:n,:n]=np.eye(n);matrix[n:2*n,:n]=-np.eye(n)
    matrix[-2,0]=1.;matrix[-1,0]=-1.;matrix[-2:,-1]=-1.;bound=np.r_[np.full(2*n,5.),last_u,-last_u]
    slack=matrix@x-bound;kkt=max(0.,float(max(slack)),float(max(-z)),float(max(abs(p@x+q+matrix.T@z))),float(max(abs(z*slack))))
    assert abs(float(np.clip(x[0],-5,5))-request)<1e-12 and abs(kkt-float(row['first_move_KKT_residual']))<1e-7
    if row['solver_success']=='True':assert kkt<=1.01e-7
    return kkt

@lru_cache(maxsize=128)
def force_window(mass,count,sigma):
    c=np.array([[1.,0.,0.]])
    a,b,*_=cont2discrete((np.array([[0.,1.,0.],[-4/mass,-.6/mass,1/mass],[0.,0.,0.]]),
        np.array([[0.],[1/mass],[0.]]),c,np.zeros((1,1))),.02)
    cov=solve_discrete_are(a.T,c.T,np.diag([1e-10,1e-8,sigma**2]),np.array([[.005**2]]))
    powers=np.array([np.linalg.matrix_power(a[:2,:2],j) for j in range(count+1)])
    f=powers[:,0,:];g=toeplitz(np.r_[0.,[(powers[j]@b[:2,0])[0] for j in range(count)]],np.zeros(count))
    return a[:2,:2],b[:2,0],f,g,.005**2*np.linalg.inv(cov)

def force_mhe_qp(k,row,ctl,raw,u):
    if not row.get('mhe_primal'):return None
    lo=int(row['window_start']);end=int(row['window_end']);count=end-lo;size=count+2;ndiff=count-1;delay=k-end
    a,b,f,g,weight=force_window(float(row['estimated_mass']),count,ctl['force_sigma']);scale=np.diag([.01,.1])
    prior=np.array([float(row[t]) for t in ('arrival_output','arrival_velocity','arrival_force')])
    residual=np.array([float(raw[j+delay]['measurement']) for j in range(lo,end+1)])-f@prior[:2]-g@u[lo:end]
    design=np.column_stack((f@scale,g));arrival=np.zeros((3,size));arrival[:2,:2]=scale;arrival[2,2]=1.
    center=np.array([0.,0.,prior[2]]);h=design.T@design+arrival.T@weight@arrival;linear=-design.T@residual-arrival.T@weight@center
    q=np.r_[2*linear,np.full(ndiff,ctl['force_tv_weight']*.005**2)];p=np.zeros((len(q),len(q)));p[:size,:size]=h+h.T
    active=(np.arange(lo,end)*.02>=1.2-1e-12)&(np.arange(lo,end)*.02<10.2-1e-12)
    select=np.zeros((count,len(q)));select[:,2:2+count]=np.eye(count);fixed=select[~active];free=select[active]
    diff=np.zeros((ndiff,len(q)));diff[:,2:2+count]=np.diff(np.eye(count),axis=0);diff[:,size:]=-np.eye(ndiff)
    negative=diff.copy();negative[:,2:2+count]*=-1
    matrix=np.vstack((fixed,free,-free,diff,negative));bound=np.r_[np.zeros(len(fixed)),np.full(2*len(free),2.),np.zeros(2*ndiff)]
    x=np.array(json.loads(row['mhe_primal']));z=np.array(json.loads(row['mhe_dual']));assert len(x)==len(q) and len(z)==len(bound)
    slack=matrix@x-bound;nf=len(fixed)
    kkt=max(0.,float(max(abs(slack[:nf]),default=0.)),float(max(slack[nf:])),float(max(-z[nf:])),
        float(max(abs(p@x+q+matrix.T@z))),float(max(abs(z[nf:]*slack[nf:]))))
    assert abs(kkt-float(row['mhe_KKT_residual']))<1e-8
    if row['mhe_success']=='True':assert kkt<=1.01e-7
    state=prior[:2]+scale@x[:2]
    for j,uj in enumerate(u[lo:end]):state=a@state+b*(uj+x[2+j])
    assert max(abs(state-np.array([float(row['observed_output']),float(row['observed_velocity'])])))<1e-7
    assert abs(x[2+count-1]-float(row['observed_force']))<1e-12
    return kkt

def force_estimator_replay(ctl,log,raw,u,delay,bank):
    ads,bds,gains=bank;z=np.zeros((53,3));nominal=np.zeros((53,2));priors=[];prior_error=state_error=0.;samples=0;maxkkt=0.
    for k,row in enumerate(log):
        index=round((float(row['estimated_mass'])-.5)/.025)
        if k>=delay:
            priors.append(z.copy());post=z+gains*(float(raw[k]['measurement'])-z[:,0])[:,None]
        else:post=z.copy()
        if row['mhe_active']=='True':
            lo=int(row['window_start']);end=int(row['window_end']);assert end==k-delay and lo==max(0,end-round(ctl['history_window_s']/.02))
            arrival=np.array([float(row[t]) for t in ('arrival_output','arrival_velocity','arrival_force')])
            error=float(max(abs(arrival-priors[lo][index])));prior_error=max(prior_error,error);assert error<1e-7
            observed=np.array([float(row['observed_output']),float(row['observed_velocity'])]);force=float(row['observed_force'])
            current=observed.copy();a=ads[index,:2,:2];b=bds[index,:2]
            for j in range(end,k):current=a@current+b*(u[j]+(force if 1.2-1e-12<=j*.02<10.2-1e-12 else 0.))
            expected=np.r_[current,force if k*.02<10.2-1e-12 else 0.]
        else:assert (k-delay)*.02<1.2-1e-12;expected=np.r_[nominal[index],0.]
        error=max(abs(expected[j]-float(row[t])) for j,t in enumerate(('estimated_output','estimated_velocity','estimated_disturbance')))
        state_error=max(state_error,error);assert error<1e-7
        if row.get('mhe_primal'):
            residual=force_mhe_qp(k,row,ctl,raw,u);maxkkt=max(maxkkt,residual);samples+=1
        if k>=delay:z=np.einsum('nij,nj->ni',ads,post)+bds*(u[k-delay] if delay else u[k])
        nominal=np.einsum('nij,nj->ni',ads[:,:2,:2],nominal)+bds[:,:2]*u[k]
    return dict(max_prior_error=prior_error,max_state_error=state_error,sampled_force_MHE_QPs=samples,max_sampled_force_MHE_KKT=maxkkt)
