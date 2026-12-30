"""Research-only bounded force TV-MHE, using arrived measurements and actual inputs."""
import json
from functools import lru_cache
import numpy as np
from scipy import sparse
from scipy.linalg import solve_discrete_are, toeplitz
import clarabel
from preview_bank_mpc import PreviewBankMPC, bank_matrices
from preview_tv_clarabel_mpc import settings, EVIDENCE_SAMPLES

@lru_cache(maxsize=128)
def window_matrices(index, dt, count, force_sigma, noise_std):
    _, ads, bds, _, _ = bank_matrices(dt, 0, force_sigma, noise_std)
    a=ads[index,:2,:2];b=bds[index,:2];powers=np.array([np.linalg.matrix_power(a,j) for j in range(count+1)])
    f=powers[:,0,:];impulse=np.r_[0.,[(powers[j]@b)[0] for j in range(count)]]
    g=toeplitz(impulse,np.zeros(count))
    covariance=solve_discrete_are(ads[index].T,np.array([[1.,0.,0.]]).T,
        np.diag([1e-10,1e-8,force_sigma**2]),np.array([[noise_std**2]]))
    return a,b,powers,f,g,covariance

class PreviewForceTVMHEMPC(PreviewBankMPC):
    def __init__(self,*args,history_window_s=1.,force_tv_weight=2.,**kwargs):
        if history_window_s<=0 or force_tv_weight<=0:raise ValueError('invalid TV-MHE settings')
        self.history_window_s=history_window_s;self.force_tv_weight=force_tv_weight
        super().__init__(*args,**kwargs)
    def reset(self):
        super().reset();self.measurements=[];self.prior_history=[];self.all_inputs=[];self.mhe_solvers={};self.mhe_log=[]
    def to_config(self):
        return dict(super().to_config(),estimator='bounded_force_total_variation_MHE',history_window_s=self.history_window_s,
            force_tv_weight=self.force_tv_weight,force_bounds=[-2.,2.],possible_force_interval_s=[1.2,10.2],
            arrival_prior='pre_window_KF_prior_all_models',arrival_covariance='steady_state_KF_prediction_covariance',
            initial_state_scale=[.01,.1],mhe_solver='clarabel',clarabel_version=clarabel.__version__,
            estimator_uses_arrived_measurements_only=True,estimator_residual_limit=1e-7)
    def feedback_state(self,current,measurement,dt):
        sample=self.k-self.delay
        info=dict(sample_index=self.k,mhe_active=False,mhe_success=True,mhe_KKT_residual=0.,mhe_status='known_no_force_startup',
            window_start=None,window_end=None,arrival_output=None,arrival_velocity=None,arrival_force=None,
            observed_output=None,observed_velocity=None,observed_force=None,mhe_primal=None,mhe_dual=None)
        if sample>=0:
            assert len(self.measurements)==sample
            self.measurements.append(float(measurement));self.prior_history.append(self.z.copy())
        if sample*dt<1.2-1e-12:
            self.mhe_log.append(info);return np.r_[self.open[self.index],0.]
        count=min(sample,round(self.history_window_s/dt));lo=sample-count
        a,b,powers,f,g,cov=window_matrices(self.index,dt,count,self.force_sigma,self.noise_std)
        prior=self.prior_history[lo][self.index];scale=np.diag([.01,.1]);size=2+count;ndiff=count-1
        design=np.column_stack((f@scale,g));arrival=np.zeros((3,size));arrival[:2,:2]=scale;arrival[2,2]=1.
        center=np.array([0.,0.,prior[2]]);weight=self.noise_std**2*np.linalg.inv(cov)
        residual=np.asarray(self.measurements[lo:sample+1])-f@prior[:2]-g@np.asarray(self.all_inputs[lo:sample])
        h=design.T@design+arrival.T@weight@arrival
        linear=-design.T@residual-arrival.T@weight@center
        q=np.r_[2*linear,np.full(ndiff,self.force_tv_weight*self.noise_std**2)]
        active=((np.arange(lo,sample)*dt>=1.2-1e-12)&(np.arange(lo,sample)*dt<10.2-1e-12))
        key=(self.index,count,tuple(active));full_size=size+ndiff
        if key not in self.mhe_solvers:
            select=np.zeros((count,full_size));select[:,2:2+count]=np.eye(count)
            fixed=select[~active];free=select[active]
            diff=np.zeros((ndiff,full_size));diff[:,2:2+count]=np.diff(np.eye(count),axis=0);diff[:,size:]=-np.eye(ndiff)
            negative=diff.copy();negative[:,2:2+count]*=-1
            matrix=sparse.csc_matrix(np.vstack((fixed,free,-free,diff,negative)))
            bound=np.r_[np.zeros(len(fixed)),np.full(2*len(free),2.),np.zeros(2*ndiff)]
            cones=([clarabel.ZeroConeT(len(fixed))] if len(fixed) else [])+[clarabel.NonnegativeConeT(len(bound)-len(fixed))]
            quadratic=sparse.block_diag((sparse.csc_matrix(h+h.T),sparse.csc_matrix((ndiff,ndiff))),format='csc')
            solver=clarabel.DefaultSolver(sparse.triu(quadratic,format='csc'),q,matrix,bound,cones,settings())
            self.mhe_solvers[key]=(solver,quadratic,matrix,bound,len(fixed))
        solver,quadratic,matrix,bound,nfixed=self.mhe_solvers[key];solver.update(q=q);solution=solver.solve()
        primal=np.asarray(solution.x);dual=np.asarray(solution.z);valid=np.isfinite(primal).all() and np.isfinite(dual).all()
        kkt=1e10
        if valid:
            slack=matrix@primal-bound
            kkt=max(float(max(abs(slack[:nfixed]),default=0.)),float(max(slack[nfixed:],default=0.)),
                float(max(-dual[nfixed:],default=0.)),float(max(abs(quadratic@primal+q+matrix.T@dual))),
                float(max(abs(dual[nfixed:]*slack[nfixed:]),default=0.)),0.)
        success=bool(valid and solution.status==clarabel.SolverStatus.Solved and kkt<=1e-7)
        if valid:
            state=prior[:2]+scale@primal[:2];force=primal[2:2+count]
            for j,uj in enumerate(self.all_inputs[lo:sample]):state=a@state+b*(uj+force[j])
            dhat=float(force[-1]);observed=state.copy()
            for j in range(sample,self.k):state=a@state+b*(self.all_inputs[j]+(dhat if 1.2-1e-12<=j*dt<10.2-1e-12 else 0.))
            result=np.r_[state,dhat if self.k*dt<10.2-1e-12 else 0.]
        else:result=current;observed=np.full(2,np.nan);dhat=float(current[2])
        info.update(mhe_active=True,mhe_success=success,mhe_KKT_residual=kkt,mhe_status=str(solution.status),
            window_start=lo,window_end=sample,arrival_output=float(prior[0]),arrival_velocity=float(prior[1]),arrival_force=float(prior[2]),
            observed_output=float(observed[0]),observed_velocity=float(observed[1]),observed_force=dhat,
            mhe_primal=json.dumps(primal.tolist(),separators=(',',':')) if valid and self.k in EVIDENCE_SAMPLES else None,
            mhe_dual=json.dumps(dual.tolist(),separators=(',',':')) if valid and self.k in EVIDENCE_SAMPLES else None)
        self.mhe_log.append(info);return result
    def command(self,reference,measurement,dt):
        u=super().command(reference,measurement,dt);info=self.mhe_log[-1];log=self._observer_log[-1]
        log.update(info);log['control_QP_residual']=log['projected_gradient']
        log['projected_gradient']=max(log['projected_gradient'],info['mhe_KKT_residual'])
        log['solver_success']=bool(log['solver_success'] and info['mhe_success'])
        return u
    def observe_applied(self,applied):
        self.all_inputs.append(float(applied));super().observe_applied(applied)
