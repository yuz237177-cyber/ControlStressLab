"""Exact L1 penalty on the current move, preserving unpenalized future recourse."""
import json
import numpy as np
from scipy import sparse
import clarabel
from preview_excursion_cost_mpc import PreviewExcursionCostMPC
from preview_bank_mpc import forecast_matrices
from preview_tv_clarabel_mpc import settings,EVIDENCE_SAMPLES
class PreviewFirstMoveL1MPC(PreviewExcursionCostMPC):
    def __init__(self,*args,first_move_l1=1e-4,**kwargs):
        if first_move_l1<=0:raise ValueError('invalid first move cost')
        self.first_move_l1=first_move_l1;super().__init__(*args,**kwargs)
    def reset(self):super().reset();self.first_solvers={}
    def to_config(self):
        return dict(super().to_config(),first_move_l1=self.first_move_l1,first_move_epigraph=True,
            solver='clarabel_first_move_L1',solver_residual_kind='first_move_epigraph_KKT_max',
            clarabel_version=clarabel.__version__,base_state_preparation_QP_discarded=True)
    def command(self,reference,measurement,dt):
        super().command(reference,measurement,dt);log=self._observer_log[-1];base_success=log['solver_success']
        n=self.horizon;future=self.k+np.arange(1,n+1);refs=self.reference_targets(np.minimum(future,len(self.reference_values)-1),dt)
        qmask=(future*dt>=.5-1e-12).astype(float);f,g=forecast_matrices(self.index,dt,n)
        state=np.array([log[t] for t in ('estimated_output','estimated_velocity','estimated_disturbance')]);diff=np.eye(n)-np.eye(n,k=-1)
        target=np.r_[self.last_u,np.zeros(n-1)];h=g.T@(qmask[:,None]*g)+self.move_weight*(diff.T@diff)+self.input_weight*np.eye(n);h=(h+h.T)/2
        linear=g.T@(qmask*(f@state-refs))-self.move_weight*diff.T@target-self.input_weight*(4*refs-state[2]);vector=np.r_[2*linear,self.first_move_l1]
        quadratic=sparse.block_diag((sparse.csc_matrix(2*h),sparse.csc_matrix((1,1))),format='csc');upper=np.r_[np.full(2*n,self.limit),self.last_u,-self.last_u]
        key=(self.index,int(sum(qmask==0)))
        if key not in self.first_solvers:
            matrix=np.zeros((2*n+2,n+1));matrix[:n,:n]=np.eye(n);matrix[n:2*n,:n]=-np.eye(n)
            matrix[-2,0]=1.;matrix[-1,0]=-1.;matrix[-2:,-1]=-1.;matrix=sparse.csc_matrix(matrix)
            solver=clarabel.DefaultSolver(sparse.triu(quadratic,format='csc'),vector,matrix,upper,[clarabel.NonnegativeConeT(2*n+2)],settings())
            self.first_solvers[key]=(solver,matrix)
        solver,matrix=self.first_solvers[key];solver.update(P=sparse.triu(quadratic,format='csc'),q=vector,b=upper);solution=solver.solve()
        primal=np.asarray(solution.x);dual=np.asarray(solution.z);valid=np.isfinite(primal).all() and np.isfinite(dual).all();residual=1e10;u=self.last_u
        if valid:
            slack=matrix@primal-upper;residual=max(0.,float(max(slack)),float(max(-dual)),float(max(abs(quadratic@primal+vector+matrix.T@dual))),float(max(abs(dual*slack))))
            u=float(np.clip(primal[0],-self.limit,self.limit))
        log.update(requested_input=u,solver_success=bool(base_success and valid and solution.status==clarabel.SolverStatus.Solved and residual<=1e-7),
            projected_gradient=residual,first_move_KKT_residual=residual,first_move_solver_status=str(solution.status),
            first_move_primal=json.dumps(primal.tolist(),separators=(',',':')) if valid and self.k in EVIDENCE_SAMPLES else None,
            first_move_dual=json.dumps(dual.tolist(),separators=(',',':')) if valid and self.k in EVIDENCE_SAMPLES else None)
        return u
