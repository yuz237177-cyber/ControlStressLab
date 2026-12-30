"""Bounded MPC with an explicit L1 total-variation epigraph objective."""
import json
import numpy as np
from scipy import sparse
import osqp
from preview_event_reserve_mpc import PreviewEventReserveMPC
from preview_bank_mpc import forecast_matrices
EVIDENCE_SAMPLES={0,25,59,65,71,90,135,300,599}
def solve_with_retry(solver,primary_iterations):
    solver.update_settings(max_iter=primary_iterations)
    result=solver.solve(raise_error=False);total=int(result.info.iter);attempts=1
    if result.info.status_val!=1:
        solver.update_settings(max_iter=max(20000,2*primary_iterations))
        result=solver.solve(raise_error=False);total+=int(result.info.iter);attempts+=1
    return result,total,attempts
class PreviewTVMPC(PreviewEventReserveMPC):
    def __init__(self,*args,l1_weight=.01,l2_move_weight=1e-5,tv_max_iterations=10000,**kwargs):
        if l1_weight<=0 or l2_move_weight<0:raise ValueError('invalid TV objective')
        self.l1_weight=l1_weight;self.l2_move_weight=l2_move_weight;self.tv_max_iterations=tv_max_iterations
        super().__init__(*args,**kwargs)
    def reset(self):
        super().reset();self.tv_solvers={}
    def to_config(self):
        result=dict(super().to_config())
        for name in ('quiet_low','quiet_high','quiet_weight','active_weight','positive_active_weight','evidence_threshold',
            'force_gate_low','force_gate_span','active_cost_uses_estimated_force_only','mass_schedule_uses_estimate_only'):
            result.pop(name,None)
        result.update(action_cost='L1_total_variation_plus_small_L2',l1_mpc=True,l1_weight=self.l1_weight,
            move_weight=self.l2_move_weight,l2_move_weight=self.l2_move_weight,solver='osqp_tv_epigraph',osqp_version=osqp.__version__,
            solver_iterations=3*self.tv_max_iterations,primary_iteration_limit=self.tv_max_iterations,retry_iteration_limit=2*self.tv_max_iterations,
            solver_residual_kind='epigraph_KKT_max',base_state_preparation_QP_discarded=True)
        return result
    def command(self,reference,measurement,dt):
        super().command(reference,measurement,dt)
        log=self._observer_log[-1];base_status=log['solver_success'];base_iterations=log['solver_iterations']
        n=self.horizon;future=self.k+np.arange(1,n+1);positions=np.minimum(future,len(self.reference_values)-1)
        refs=self.reference_targets(positions,dt);qmask=(future*dt>=.5-1e-12).astype(float)
        state=np.array([log[t] for t in ('estimated_output','estimated_velocity','estimated_disturbance')]);f,g=forecast_matrices(self.index,dt,n)
        diff=np.eye(n)-np.eye(n,k=-1);target=np.zeros(n);target[0]=self.last_u
        h=g.T@(qmask[:,None]*g)+self.l2_move_weight*(diff.T@diff)+self.input_weight*np.eye(n);h=(h+h.T)/2
        linear=g.T@(qmask*(f@state-refs))-self.l2_move_weight*diff.T@target-self.input_weight*(4*refs-state[2])
        vector=np.r_[2*linear,np.full(n,self.l1_weight)];lower=np.r_[np.full(n,-self.limit),np.full(2*n,-np.inf)]
        upper=np.r_[np.full(n,self.limit),target,-target];key=(self.index,int(sum(qmask==0)))
        if key not in self.tv_solvers:
            eye=sparse.eye(n,format='csc');zero=sparse.csc_matrix((n,n))
            matrix=sparse.vstack((sparse.hstack((eye,zero)),sparse.hstack((sparse.csc_matrix(diff),-eye)),sparse.hstack((-sparse.csc_matrix(diff),-eye))),format='csc')
            quadratic=sparse.block_diag((sparse.csc_matrix(2*h),zero),format='csc');solver=osqp.OSQP()
            solver.setup(P=sparse.triu(quadratic,format='csc'),q=vector,A=matrix,l=lower,u=upper,
                verbose=False,eps_abs=1e-8,eps_rel=0.,polishing=True,adaptive_rho_interval=25,max_iter=self.tv_max_iterations)
            self.tv_solvers[key]=(solver,quadratic,matrix)
        solver,quadratic,matrix=self.tv_solvers[key];solver.update(q=vector,l=lower,u=upper)
        solution,total_iterations,attempts=solve_with_retry(solver,self.tv_max_iterations)
        valid=solution.x is not None and solution.y is not None and np.isfinite(solution.x).all() and np.isfinite(solution.y).all()
        primal=dual=None;residual=1e10;u=self.last_u
        if valid:
            primal=solution.x;dual=solution.y;values=matrix@primal
            feasibility=max(0.,float(max(values-upper)),float(max(lower[:n]-values[:n])))
            stationarity=float(max(abs(quadratic@primal+vector+matrix.T@dual)))
            sign=float(max(0.,max(-dual[n:])))
            complement=max(float(max(abs(np.maximum(dual,0)*(values-upper)))),float(max(abs(np.minimum(dual[:n],0)*(values[:n]-lower[:n])))))
            residual=max(feasibility,stationarity,sign,complement);u=float(np.clip(primal[0],-self.limit,self.limit))
        log.update(requested_input=u,solver_success=bool(base_status and valid and solution.info.status_val==1 and residual<=1e-7),
            solver_iterations=total_iterations,osqp_attempts=attempts,projected_gradient=residual,effective_move_weight=self.l2_move_weight,
            base_QP_iterations=base_iterations,osqp_status=solution.info.status,osqp_primal_residual=float(solution.info.prim_res),
            osqp_dual_residual=float(solution.info.dual_res),epigraph_KKT_residual=residual,
            epigraph_primal=json.dumps(primal.tolist(),separators=(',',':')) if valid and self.k in EVIDENCE_SAMPLES else None,
            epigraph_dual=json.dumps(dual.tolist(),separators=(',',':')) if valid and self.k in EVIDENCE_SAMPLES else None)
        return u
