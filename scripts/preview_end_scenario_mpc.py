"""Conditional bounded-pulse-end scenario MPC; no actual future load access."""
from functools import lru_cache
import numpy as np
from scipy.linalg import cholesky,solve_triangular
from scipy.optimize import lsq_linear
from preview_bank_mpc import forecast_matrices
from preview_pulse_mpc import pulse_dictionary
from preview_reserve_mpc import PreviewReserveMPC

@lru_cache(maxsize=32)
def branching_maps(n,common):
    dim=2*n-common;p=np.zeros((n,dim));q=p.copy();p[:common,:common]=np.eye(common);q[:common,:common]=np.eye(common)
    p[common:,common:n]=np.eye(n-common);q[common:,n:]=np.eye(n-common)
    return p,q,np.eye(n)-np.eye(n,k=-1)

class PreviewEndScenarioMPC(PreviewReserveMPC):
    def __init__(self,*args,common_steps=1,scenario_iterations=3,**kwargs):
        self.common_steps=common_steps;self.scenario_iterations=scenario_iterations;super().__init__(*args,**kwargs)
    def to_config(self):return dict(super().to_config(),common_steps=self.common_steps,scenario_iterations=self.scenario_iterations,uncertain_end_scenarios=True)
    def command(self,reference,measurement,dt):
        base_u=super().command(reference,measurement,dt);log=self._observer_log[-1]
        log.update(scenario_count=1,scenario_max_cost=None,scenario_solve_count=0)
        fit=self.pulse_log[-1]
        if fit['estimated_onset_s'] is None:return base_u
        onset=round(fit['estimated_onset_s']/dt);observed=self.k-self.delay;estimated_end=round(fit['estimated_end_s']/dt)
        if estimated_end<=observed:return base_u
        earliest=max(onset+round(.6/dt),observed);latest=onset+round(2.4/dt)
        if earliest>=latest:return base_u
        n=self.horizon;future=self.k+np.arange(1,n+1);positions=np.minimum(future,len(self.reference_values)-1);refs=self.reference_targets(positions,dt);q=(future*dt>=.5-1e-12).astype(float)
        f,g=forecast_matrices(self.index,dt,n);cur=self.open[self.index];step,_,_=pulse_dictionary(self.index,dt,len(self.reference_values)+n+1)
        amplitude=fit['estimated_amplitude'];parts=[];maps,difference=branching_maps(n,self.common_steps)[:2],branching_maps(n,self.common_steps)[2]
        target=np.zeros(n);target[0]=self.last_u
        for end,p in zip((earliest,latest),maps):
            age=np.maximum(future-onset,0);ended=np.maximum(future-end,0)
            offset=f[:,:2]@cur+amplitude*(step[age,0]-np.where(future>=end,step[ended,0],0.))
            force=np.where((future>=onset)&(future<end),amplitude,0.);eq=4*refs-force;gp=g@p;dp=difference@p
            h=gp.T@(q[:,None]*gp)+self.move_weight*(dp.T@dp)+self.input_weight*(p.T@p)+1e-10*np.eye(p.shape[1])
            linear=gp.T@(q*(offset-refs))-self.move_weight*dp.T@target-self.input_weight*p.T@eq
            constant=float(np.sum(q*(offset-refs)**2)+self.move_weight*(target@target)+self.input_weight*(eq@eq))
            parts.append((h,linear,constant))
        lo=0.;hi=1.;solutions=[];statuses=[];residuals=[]
        for _ in range(self.scenario_iterations):
            weight=(lo+hi)/2;h=weight*parts[0][0]+(1-weight)*parts[1][0];linear=weight*parts[0][1]+(1-weight)*parts[1][1]
            factor=cholesky(h,lower=True);rhs=solve_triangular(factor,-linear,lower=True)
            sol=lsq_linear(factor.T,rhs,bounds=(-self.limit,self.limit),method='bvls',tol=1e-9,max_iter=self.solver_iterations)
            if not np.isfinite(sol.x).all():raise ArithmeticError('nonfinite scenario QP')
            values=[float(sol.x@a@sol.x+2*b@sol.x+c) for a,b,c in parts];solutions.append((max(values),sol.x));statuses.append(bool(sol.success))
            grad=2*(h@sol.x+linear);residuals.append(float(np.max(abs(sol.x-np.clip(sol.x-grad,-self.limit,self.limit)))))
            if values[0]>values[1]:lo=weight
            else:hi=weight
        best=min(solutions,key=lambda x:x[0]);u=float(np.clip(best[1][0],-self.limit,self.limit))
        log.update(requested_input=u,scenario_count=2,scenario_max_cost=best[0],scenario_solve_count=len(solutions),solver_success=log['solver_success'] and all(statuses),projected_gradient=max(log['projected_gradient'],*residuals))
        return u
