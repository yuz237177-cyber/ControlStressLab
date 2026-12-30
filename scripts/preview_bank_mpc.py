"""Research-only reference-preview MPC: no plant/scenario/load object access."""
from functools import lru_cache
import math
import numpy as np
from scipy.linalg import expm,solve_discrete_are,toeplitz,cholesky,solve_triangular
from scipy.optimize import minimize,lsq_linear

@lru_cache(maxsize=32)
def bank_matrices(dt,delay,force_sigma,noise_std):
    masses=np.linspace(.5,1.8,53);ads=[];bds=[];gains=[];pred=[]
    for mass in masses:
        a=np.array([[0.,1.,0.],[-4/mass,-.6/mass,1/mass],[0.,0.,0.]])
        block=np.zeros((4,4));block[:3,:3]=a;block[1,3]=1/mass;s=expm(block*dt);ad=s[:3,:3];bd=s[:3,3]
        c=np.array([[1.,0.,0.]]);q=np.diag([1e-10,1e-8,force_sigma**2]);r=np.array([[noise_std**2]])
        prior=solve_discrete_are(ad.T,c.T,q,r);gain=prior[:,0]/(prior[0,0]+noise_std**2)
        ads.append(ad);bds.append(bd);gains.append(gain);pred.append(np.linalg.matrix_power(ad,delay))
    return masses,np.array(ads),np.array(bds),np.array(gains),np.array(pred)

@lru_cache(maxsize=1024)
def forecast_matrices(index,dt,n):
    masses,ads,bds,_,_=bank_matrices(dt,0,.5,.005);a=ads[index];b=bds[index]
    powers=np.array([np.linalg.matrix_power(a,i+1)[0] for i in range(n)])
    h=np.array([(np.linalg.matrix_power(a,i)@b)[0] for i in range(n)])
    g=toeplitz(h,np.r_[h[0],np.zeros(n-1)])
    return powers,g

class PreviewBankMPC:
    def __init__(self,reference_values,dt=.02,input_limit=5.,horizon=80,move_weight=1e-4,input_weight=1e-6,force_sigma=.5,noise_std=.005,solver_iterations=100,solver='lbfgsb'):
        self.reference_values=tuple(float(v) for v in reference_values);self.dt=dt;self.limit=input_limit;self.horizon=horizon
        self.move_weight=move_weight;self.input_weight=input_weight;self.force_sigma=force_sigma;self.noise_std=noise_std;self.solver_iterations=solver_iterations;self.solver=solver
        if not self.reference_values or dt<=0 or input_limit<=0 or not 4<=horizon<=200:raise ValueError('invalid preview research configuration')
        self.reset()
    def to_config(self):
        return dict(reference_values=list(self.reference_values),dt=self.dt,input_limit=self.limit,horizon=self.horizon,move_weight=self.move_weight,input_weight=self.input_weight,
            force_sigma=self.force_sigma,noise_std=self.noise_std,solver_iterations=self.solver_iterations,solver=self.solver,mass_grid=[.5,1.8,53],mass_identification_freeze_s=.9,
            reference_only_preview=True,true_mass_access=False,disturbance_preview=False)
    def reset(self):
        self.k=0;self.delay=0;self.z=np.zeros((53,3));self.post=self.z.copy();self.open=np.zeros((53,2));self.open_outputs=[np.zeros(53)];self.sse=np.zeros(53)
        self.index=26;self.history=[];self.last_u=0.;self.warm=np.zeros(self.horizon);self._observer_log=[];self.configured=False
    def configure_sampling(self,dt,measurement_delay_s):
        if abs(dt-self.dt)>1e-12 or abs(measurement_delay_s/dt-round(measurement_delay_s/dt))>1e-8:raise ValueError('fixed integer sample age required')
        self.delay=round(measurement_delay_s/dt);self.masses,self.ads,self.bds,self.gains,self.pred=bank_matrices(dt,self.delay,self.force_sigma,self.noise_std)
        self.configured=True
    def command(self,reference,measurement,dt):
        if not self.configured:self.configure_sampling(dt,0.)
        if abs(dt-self.dt)>1e-12 or abs(reference-self.reference_values[min(self.k,len(self.reference_values)-1)])>1e-10:raise ValueError('reference preview and actual reference disagree')
        if self.k>=self.delay:
            sample=self.k-self.delay
            if self.k*dt<=.9+1e-12:
                self.sse+=(measurement-self.open_outputs[sample])**2
                if sample*dt>=.08-1e-12:self.index=int(np.argmin(self.sse))
            self.post=self.z+self.gains*(measurement-self.z[:,0])[:,None]
            current=self.pred[self.index]@self.post[self.index]
            for j,u in enumerate(self.history):current+=np.linalg.matrix_power(self.ads[self.index],self.delay-1-j)@self.bds[self.index]*u
        else:current=np.r_[self.open[self.index],0.];self.post=self.z.copy()
        current=self.feedback_state(current,measurement,dt)
        n=self.horizon;f,g=forecast_matrices(self.index,dt,n)
        positions=np.minimum(np.arange(self.k+1,self.k+n+1),len(self.reference_values)-1);refs=self.reference_targets(positions,dt)
        q=((np.arange(self.k+1,self.k+n+1)*dt)>=.5-1e-12).astype(float)
        difference=np.eye(n)-np.eye(n,k=-1);target=np.zeros(n);target[0]=self.last_u
        h=g.T@(q[:,None]*g)+self.move_weight*(difference.T@difference)+self.input_weight*np.eye(n)
        linear=g.T@(q*(f@current-refs))-self.move_weight*difference.T@target-self.input_weight*(4*refs-current[2])
        def objective(u):return float(u@h@u+2*linear@u),2*(h@u+linear)
        if self.solver=='bvls':
            factor=cholesky(h,lower=True);rhs=solve_triangular(factor,-linear,lower=True)
            sol=lsq_linear(factor.T,rhs,bounds=(-self.limit,self.limit),method='bvls',tol=1e-9,max_iter=self.solver_iterations)
        elif self.solver=='lbfgsb':sol=minimize(objective,self.warm,jac=True,bounds=[(-self.limit,self.limit)]*n,method='L-BFGS-B',options={'maxiter':self.solver_iterations,'ftol':1e-12,'gtol':1e-7,'maxls':30,'maxcor':15})
        else:raise ValueError('unknown research QP solver')
        if not np.isfinite(sol.x).all():raise ArithmeticError('nonfinite MPC solution')
        u=np.clip(sol.x,-self.limit,self.limit);grad=2*(h@u+linear);projected=float(np.max(abs(u-np.clip(u-grad,-self.limit,self.limit))))
        self.warm=np.r_[u[1:],u[-1]]
        self._observer_log.append(dict(sample_index=self.k,estimated_mass=float(self.masses[self.index]),mass_frozen=self.k*dt>.9,
            estimated_output=float(current[0]),estimated_velocity=float(current[1]),estimated_disturbance=float(current[2]),
            solver_success=bool(sol.success),solver_iterations=int(sol.nit),projected_gradient=projected,requested_input=float(u[0])))
        return float(u[0])
    def feedback_state(self,current,measurement,dt):return current
    def reference_targets(self,positions,dt):return np.array(self.reference_values)[positions]
    def observe_applied(self,applied):
        if self.k>=self.delay:
            aligned=self.history[0] if self.delay else applied;self.z=np.einsum('nij,nj->ni',self.ads,self.post)+self.bds*aligned
        self.open=np.einsum('nij,nj->ni',self.ads[:,:2,:2],self.open)+self.bds[:,:2]*applied
        self.open_outputs.append(self.open[:,0].copy());self.history.append(float(applied))
        if len(self.history)>self.delay:self.history.pop(0)
        self.last_u=applied;self.k+=1
