"""The same L1 epigraph MPC solved by a primal-dual interior-point method."""
import json
import numpy as np
from scipy import sparse
import clarabel
from preview_event_reserve_mpc import PreviewEventReserveMPC
from preview_bank_mpc import forecast_matrices
EVIDENCE_SAMPLES={0,25,59,65,71,90,135,300,599}
def settings():
    s=clarabel.DefaultSettings();s.verbose=False;s.max_iter=200;s.max_threads=1
    s.tol_gap_abs=1e-10;s.tol_gap_rel=1e-10;s.tol_feas=1e-10
    s.presolve_enable=False;s.chordal_decomposition_enable=False
    return s
class PreviewTVClarabelMPC(PreviewEventReserveMPC):
    def __init__(self,*args,l1_weight=.003,l2_move_weight=1e-5,**kwargs):
        if l1_weight<=0 or l2_move_weight<0:raise ValueError('invalid TV objective')
        self.l1_weight=l1_weight;self.l2_move_weight=l2_move_weight;super().__init__(*args,**kwargs)
    def reset(self):
        super().reset();self.tv_solvers={}
    def to_config(self):
        p=dict(super().to_config())
        for name in ('quiet_low','quiet_high','quiet_weight','active_weight','positive_active_weight','evidence_threshold',
            'force_gate_low','force_gate_span','active_cost_uses_estimated_force_only','mass_schedule_uses_estimate_only'):p.pop(name,None)
        p.update(action_cost='L1_total_variation_plus_small_L2',l1_mpc=True,l1_weight=self.l1_weight,move_weight=self.l2_move_weight,
            l2_move_weight=self.l2_move_weight,solver='clarabel_tv_epigraph',clarabel_version=clarabel.__version__,solver_iterations=200,
            solver_residual_kind='epigraph_KKT_max',base_state_preparation_QP_discarded=True)
        return p
    def command(self,reference,measurement,dt):
        super().command(reference,measurement,dt);log=self._observer_log[-1];base_status=log['solver_success'];base_iterations=log['solver_iterations']
        n=self.horizon;future=self.k+np.arange(1,n+1);positions=np.minimum(future,len(self.reference_values)-1)
        refs=self.reference_targets(positions,dt);qmask=(future*dt>=.5-1e-12).astype(float)
        state=np.array([log[t] for t in ('estimated_output','estimated_velocity','estimated_disturbance')]);f,g=forecast_matrices(self.index,dt,n)
        diff=np.eye(n)-np.eye(n,k=-1);target=np.zeros(n);target[0]=self.last_u
        h=g.T@(qmask[:,None]*g)+self.l2_move_weight*(diff.T@diff)+self.input_weight*np.eye(n);h=(h+h.T)/2
        linear=g.T@(qmask*(f@state-refs))-self.l2_move_weight*diff.T@target-self.input_weight*(4*refs-state[2])
        vector=np.r_[2*linear,np.full(n,self.l1_weight)];bound=np.r_[np.full(2*n,self.limit),target,-target];key=(self.index,int(sum(qmask==0)))
        if key not in self.tv_solvers:
            eye=sparse.eye(n,format='csc');zero=sparse.csc_matrix((n,n));d=sparse.csc_matrix(diff)
            matrix=sparse.vstack((sparse.hstack((eye,zero)),sparse.hstack((-eye,zero)),sparse.hstack((d,-eye)),sparse.hstack((-d,-eye))),format='csc')
            quadratic=sparse.block_diag((sparse.csc_matrix(2*h),zero),format='csc')
            solver=clarabel.DefaultSolver(sparse.triu(quadratic,format='csc'),vector,matrix,bound,[clarabel.NonnegativeConeT(4*n)],settings())
            self.tv_solvers[key]=(solver,quadratic,matrix)
        solver,quadratic,matrix=self.tv_solvers[key];solver.update(q=vector,b=bound);solution=solver.solve()
        primal=np.asarray(solution.x);cone_dual=np.asarray(solution.z);valid=np.isfinite(primal).all() and np.isfinite(cone_dual).all()
        dual=np.r_[cone_dual[:n]-cone_dual[n:2*n],cone_dual[2*n:]];residual=1e10;u=self.last_u
        if valid:
            values=matrix@primal
            residual=max(0.,float(max(values-bound)),float(max(-(cone_dual))),float(max(abs(quadratic@primal+vector+matrix.T@cone_dual))),float(max(abs(cone_dual*(values-bound)))))
            u=float(np.clip(primal[0],-self.limit,self.limit))
        log.update(requested_input=u,solver_success=bool(base_status and valid and solution.status==clarabel.SolverStatus.Solved and residual<=1e-7),
            solver_iterations=int(solution.iterations),projected_gradient=residual,effective_move_weight=self.l2_move_weight,
            base_QP_iterations=base_iterations,clarabel_status=str(solution.status),clarabel_primal_residual=float(solution.r_prim),
            clarabel_dual_residual=float(solution.r_dual),epigraph_KKT_residual=residual,
            epigraph_primal=json.dumps(primal.tolist(),separators=(',',':')) if valid and self.k in EVIDENCE_SAMPLES else None,
            epigraph_dual=json.dumps(dual.tolist(),separators=(',',':')) if valid and self.k in EVIDENCE_SAMPLES else None)
        return u
