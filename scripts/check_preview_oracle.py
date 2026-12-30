"""Optimistic paired offline QP with a gradient-based convex lower bound."""
import itertools,json,math,sys
from pathlib import Path
import numpy as np
from scipy.signal import cont2discrete
from scipy.linalg import toeplitz
from scipy.optimize import lsq_linear
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'outputs/preview-oracle-2026-11-03'
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
def main():
    if OUT.exists():raise FileExistsError(OUT)
    OUT.mkdir();(OUT/'protocol.md').write_bytes((ROOT/'docs/PREVIEW_ORACLE_PROTOCOL.md').read_bytes());(OUT/'runner-source.py').write_bytes(Path(__file__).read_bytes());dt=.02;n=220;prefix=70;m=.5
    a,b,*_=cont2discrete((np.array([[0.,1.],[-4/m,-.6/m]]),np.array([[0.],[1/m]]),np.eye(2),np.zeros((2,1))),dt)
    h=np.array([(np.linalg.matrix_power(a,j)@b)[0,0] for j in range(n)])
    g=toeplitz(np.r_[0.,h[:-1]],np.zeros(n));evalg=g[25:];dim=2*n-prefix
    plus=np.zeros((n,dim));minus=plus.copy();plus[:prefix,:prefix]=np.eye(prefix);minus[:prefix,:prefix]=np.eye(prefix)
    plus[prefix:,prefix:n]=np.eye(n-prefix);minus[prefix:,n:]=np.eye(n-prefix)
    rows=[]
    for width,weight in itertools.product((.6,2.4),(.5,.7,.85,.95,.99)):
        disturbance=np.array([2. if 1.2-1e-12<=k*dt<1.2+width-1e-12 else 0. for k in range(n)])
        targetplus=np.full(n-25,.5)-(g@disturbance)[25:];targetminus=np.full(n-25,.5)+(g@disturbance)[25:]
        matrix=np.vstack((math.sqrt(1-weight)*(evalg@plus),math.sqrt(weight)*(evalg@minus)));target=np.r_[math.sqrt(1-weight)*targetplus,math.sqrt(weight)*targetminus]
        sol=lsq_linear(matrix,target,bounds=(-5,5),method='bvls',tol=1e-11,max_iter=2000);residual=matrix@sol.x-target;f=float(residual@residual);gradient=2*matrix.T@residual
        lower=f-float(gradient@sol.x)-5*float(np.sum(abs(gradient)));assert lower<=f+1e-8
        entry=dict(width_s=width,negative_branch_weight=weight,solver_success=bool(sol.success),solver_status=int(sol.status),iterations=int(sol.nit),
            feasible_weighted_objective=f,convex_support_lower_objective=lower,duality_gap=f-lower,
            lower_bound_worst_pair_nrmse=math.sqrt(max(0,lower)*dt/11.5)/.5,feasible_weighted_nrmse=math.sqrt(f*dt/11.5)/.5,
            common_prefix_samples=prefix,control_plus=(plus@sol.x).tolist(),control_minus=(minus@sol.x).tolist(),
            output_plus=(g@(plus@sol.x+disturbance)).tolist(),output_minus=(g@(minus@sol.x-disturbance)).tolist())
        rows.append(entry);write(OUT/'results.json',rows);print(width,weight,entry['lower_bound_worst_pair_nrmse'],entry['duality_gap'],flush=True)
    write(OUT/'summary.json',dict(optimistic_planning_problems=10,maximum_necessary_bound=max(r['lower_bound_worst_pair_nrmse'] for r in rows),new_closed_loop_runs=0,
        uses_true_future_disturbance_only_as_offline_relaxation=True,deployable_controller=False))
if __name__=='__main__':main()
