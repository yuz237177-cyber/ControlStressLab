"""Scoped offline necessity check for equilibrium or constant-reserve reactions."""
import itertools,json,math
from pathlib import Path
import numpy as np
from scipy.linalg import toeplitz
from scipy.signal import cont2discrete
from scipy.optimize import lsq_linear
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'outputs/preview-reserve-oracle-2026-11-03'
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
def main():
    if OUT.exists():raise FileExistsError(OUT)
    OUT.mkdir();(OUT/'runner-source.py').write_bytes(Path(__file__).read_bytes())
    write(OUT/'plan.json',dict(scope='Only fixed zero-velocity reserve states, not all controllers; ideal known future after first possible sample',m=.5,disturbance=-2,width=2.4,
        reserve_levels=[0,.005,.01,.015,.02,.025],onsets=[1.2,7.8],delay_to_first_effective_action=.22,window=[.5,12],limit=5,closed_loop_runs=0))
    dt=.02;n=200;prefix=11;m=.5;a,b,*_=cont2discrete((np.array([[0.,1.],[-4/m,-.6/m]]),np.array([[0.],[1/m]]),np.eye(2),np.zeros((2,1))),dt)
    h=np.array([(np.linalg.matrix_power(a,j)@b)[0,0] for j in range(n)]);g=toeplitz(np.r_[0.,h[:-1]],np.zeros(n));rows=[]
    d=np.array([-2. if k*dt<2.4-1e-12 else 0. for k in range(n)])
    for reserve,onset in itertools.product((0.,.005,.01,.015,.02,.025),(1.2,7.8)):
        x=np.array([.5+reserve,0.]);free=np.array([(np.linalg.matrix_power(a,k)@x)[0] for k in range(n)])
        target=np.full(n,.5)-free-g@d-g[:,:prefix]@np.full(prefix,4*(.5+reserve));matrix=g[:,prefix:]
        sol=lsq_linear(matrix,target,bounds=(-5,5),method='bvls',tol=1e-11,max_iter=1000);residual=matrix@sol.x-target;f=float(residual@residual);grad=2*matrix.T@residual
        lower=f-float(grad@sol.x)-5*float(np.sum(abs(grad)));constant=reserve**2*(onset-.5)
        u=np.r_[np.full(prefix,4*(.5+reserve)),sol.x]
        entry=dict(reserve=reserve,onset_s=onset,solver_success=bool(sol.success),duality_gap=f-lower,
            class_specific_nrmse_lower_bound=math.sqrt(max(0,lower*dt+constant)/11.5)/.5,feasible_relaxed_nrmse=math.sqrt((f*dt+constant)/11.5)/.5,
            inputs=u.tolist(),outputs=(free+g@(u+d)).tolist())
        rows.append(entry);write(OUT/'results.json',rows);print(reserve,onset,entry['class_specific_nrmse_lower_bound'],flush=True)
    write(OUT/'summary.json',dict(best_constant_reserve_worst_bound=min(max(r['class_specific_nrmse_lower_bound'] for r in rows if r['reserve']==b) for b in (0.,.005,.01,.015,.02,.025)),
        scope='Constant pre-event reserve only; excludes startup losses and grants exact future load after detection; not a general impossibility result',closed_loop_runs=0))
if __name__=='__main__':main()
