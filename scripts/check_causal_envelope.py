"""LP tangent relaxation of an optimistic causal branching control problem."""
import json,math
from pathlib import Path
import numpy as np
from scipy.signal import cont2discrete
from scipy.sparse import coo_matrix,vstack,save_npz
from scipy.optimize import linprog
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'outputs/causal-envelope-2026-11-03'
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
def solve(folder,onsets,mass=.5,scenarios=None,with_tv=False):
    folder.mkdir();dt=.02;n=600;m=mass;evals=np.arange(25,n);q=len(evals);count=len(onsets)
    scenarios=scenarios or [dict(start=s,amplitude=-2.,width=2.4) for s in onsets]
    a,b,*_=cont2discrete((np.array([[0.,1.],[-4/m,-.6/m]]),np.array([[0.],[1/m]]),np.eye(2),np.zeros((2,1))),dt);b=b[:,0]
    branches=[n if s.get('no_pulse') else round((s['start']+.22)/dt) for s in scenarios];shared=max(branches);offset=shared;controls=[]
    bounds=[(-5.,5.)]*shared
    for branch in branches:
        controls.append(np.r_[np.arange(branch),np.arange(offset,offset+n-branch)]);offset+=n-branch;bounds.extend([(-5.,5.)]*(n-branch))
    envelope=np.zeros((n+1,2));impulse=b.copy()
    for k in range(n):envelope[k+1]=envelope[k]+7*abs(impulse);impulse=a@impulse
    states=[];errors=[]
    for _ in onsets:
        states.append(offset);offset+=2*(n+1)
        for k in range(n+1):bounds.extend([(-float(envelope[k,0]),float(envelope[k,0])),(-float(envelope[k,1]),float(envelope[k,1]))])
        errors.append(offset);offset+=q
        bounds.extend((0.,float((.5+envelope[k,0])**2)) for k in evals)
    tv=[]
    if with_tv:
        for _ in scenarios:tv.append(offset);offset+=q-1;bounds.extend([(0.,10.)]*(q-1))
    eta=offset;offset+=1;bounds.append((0.,float(sum((.5+envelope[k,0])**2 for k in evals))))
    er=[];ec=[];ed=[];rhs=[]
    for i,start in enumerate(onsets):
        base=states[i]
        for k in range(n):
            spec=scenarios[i];disturbance=spec['amplitude'] if spec['start']-1e-12<=k*dt<spec['start']+spec['width']-1e-12 else 0.
            for component in (0,1):
                row=len(rhs);rhs.append(b[component]*disturbance)
                er.extend([row]*4);ec.extend([base+2*(k+1)+component,base+2*k,base+2*k+1,int(controls[i][k])]);ed.extend([1.,-a[component,0],-a[component,1],-b[component]])
    eq=coo_matrix((ed,(er,ec)),shape=(len(rhs),offset)).tocsr();rhs=np.array(rhs)
    tangents=np.unique(np.r_[np.linspace(-.3,.3,61),[-2.,-1.,-.5,.5,1.,2.]])
    ys=np.concatenate([base+2*evals for base in states]);zs=np.concatenate([base+np.arange(q) for base in errors]);nr=len(ys)*len(tangents)
    row=np.arange(nr);cols_z=np.repeat(zs,len(tangents));cols_y=np.repeat(ys,len(tangents))
    ub=coo_matrix((np.r_[-np.ones(nr),np.tile(-2*tangents,len(ys))],(np.r_[row,row],np.r_[cols_z,cols_y])),shape=(nr,offset)).tocsr()
    ur=[];uc=[];ud=[]
    for i,base in enumerate(errors):ur.extend([i]*(q+1));uc.extend([*(base+np.arange(q)),eta]);ud.extend([*np.ones(q),-1.])
    ub=vstack([ub,coo_matrix((ud,(ur,uc)),shape=(count,offset)).tocsr()],format='csr');urhs=np.r_[np.tile(tangents**2-tangents,len(ys)),np.zeros(count)]
    if with_tv:
        vr=[];vc=[];vd=[];vb=[]
        for i,base in enumerate(tv):
            for j,k in enumerate(range(26,n)):
                for sign in (-1.,1.):
                    row=len(vb);vr.extend([row]*3);vc.extend([int(controls[i][k]),int(controls[i][k-1]),base+j]);vd.extend([sign,-sign,-1.]);vb.append(0.)
            row=len(vb);vr.extend([row]*(q-1));vc.extend(base+np.arange(q-1));vd.extend(np.ones(q-1));vb.append(115.)
        ub=vstack([ub,coo_matrix((vd,(vr,vc)),shape=(len(vb),offset)).tocsr()],format='csr');urhs=np.r_[urhs,vb]
    objective=np.zeros(offset);objective[eta]=1.;bounds=np.array(bounds)
    save_npz(folder/'Aeq.npz',eq);save_npz(folder/'Aub.npz',ub);np.savez_compressed(folder/'problem.npz',beq=rhs,bub=urhs,objective=objective,bounds=bounds)
    write(folder/'plan.json',dict(onsets=onsets,scenarios=scenarios,nominal_mass=mass,branches=branches,states=states,errors=errors,eta_index=eta,variables=offset,inequalities=ub.shape[0],equalities=eq.shape[0],tangents=tangents.tolist(),target_squared_sum=.359375,with_action_variation_constraint=with_tv))
    sol=linprog(objective,A_ub=ub,b_ub=urhs,A_eq=eq,b_eq=rhs,bounds=bounds,method='highs-ipm',options={'time_limit':240.,'primal_feasibility_tolerance':1e-8,'dual_feasibility_tolerance':1e-8})
    receipt=dict(success=bool(sol.success),status=int(sol.status),message=sol.message,iterations=int(sol.nit),onsets=len(onsets))
    if sol.success:
        yeq=sol.eqlin.marginals;yub=np.minimum(sol.ineqlin.marginals,0.)
        residual=objective-eq.T@yeq-ub.T@yub
        lower=float(rhs@yeq+urhs@yub+np.sum(np.minimum(residual*bounds[:,0],residual*bounds[:,1])))
        value=float(sol.fun);assert lower<=value+1e-5
        np.savez_compressed(folder/'solution.npz',x=sol.x,dual_eq=yeq,dual_ub=yub)
        receipt.update(primal_objective=value,box_corrected_dual_lower=lower,duality_gap=value-lower,necessary_nrmse_lower_bound=math.sqrt(max(0.,lower)*dt/11.5)/.5,
            maximum_eq_residual=float(np.max(abs(eq@sol.x-rhs))),maximum_inequality_violation=float(max(0,np.max(ub@sol.x-urhs))))
    write(folder/'receipt.json',receipt);print(json.dumps(receipt),flush=True);return receipt
def main():
    if OUT.exists():raise FileExistsError(OUT)
    OUT.mkdir();(OUT/'protocol.md').write_bytes((ROOT/'docs/CAUSAL_ENVELOPE_PROTOCOL.md').read_bytes());(OUT/'runner-source.py').write_bytes(Path(__file__).read_bytes())
    plans=[(8,[1.2,2.2,3.2,4.2,5.2,6.2,7.2,7.8]),(16,[1.2+.44*j for j in range(16)]),(31,[1.2+.22*j for j in range(31)])];results=[]
    for count,onsets in plans:
        r=solve(OUT/f'grid-{count}',onsets);results.append(r)
        if r.get('necessary_nrmse_lower_bound',0.)>.05:break
    write(OUT/'summary.json',dict(results=results,new_closed_loop_runs=0,target_achieved=False,scope='Optimistic finite-branch causal envelope; LP dual lower bound, not a controller'))
if __name__=='__main__':main()
