"""Verify saved LP dual bounds and branch physics without product imports."""
import json,math
from pathlib import Path
import numpy as np
from scipy.signal import cont2discrete,dlsim
from scipy.sparse import load_npz
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'outputs/preview-planning-audit-2026-11-03'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def main():
    if OUT.exists():raise FileExistsError(OUT)
    OUT.mkdir();results=[]
    folders=sorted((ROOT/'outputs/causal-envelope-2026-11-03').glob('grid-*'))+sorted((ROOT/'outputs/preview-reserve-policy-2026-11-03').glob('mass-*'))
    for folder in folders:
        receipt=read(folder/'receipt.json')
        if not receipt['success']:
            results.append(dict(folder=folder.relative_to(ROOT).as_posix(),verified=False,reason='No converged solution; not a feasibility or impossibility conclusion',solver_status=receipt['status']));continue
        plan=read(folder/'plan.json');problem=np.load(folder/'problem.npz');solution=np.load(folder/'solution.npz');x=solution['x'];eq=load_npz(folder/'Aeq.npz');ub=load_npz(folder/'Aub.npz')
        bounds=problem['bounds'];yeq=solution['dual_eq'];yub=np.minimum(solution['dual_ub'],0.)
        assert np.max(abs(eq@x-problem['beq']))<1e-7 and np.max(ub@x-problem['bub'])<1e-7
        assert np.max(bounds[:,0]-x)<1e-7 and np.max(x-bounds[:,1])<1e-7
        residual=problem['objective']-eq.T@yeq-ub.T@yub
        lower=float(problem['beq']@yeq+problem['bub']@yub+np.sum(np.minimum(residual*bounds[:,0],residual*bounds[:,1])))
        assert math.isclose(lower,receipt['box_corrected_dual_lower'],abs_tol=1e-8)
        n=600;dt=.02;m=plan.get('nominal_mass',.5);system=cont2discrete((np.array([[0.,1.],[-4/m,-.6/m]]),np.array([[0.],[1/m]]),np.eye(2),np.zeros((2,1))),dt)
        scenarios=plan.get('scenarios',[dict(start=s,amplitude=-2.,width=2.4) for s in plan['onsets']]);shared=max(plan['branches']);offset=shared;max_physics=0.;max_true=0.;trajectories=[]
        impulse=system[1][:,0].copy();envelope=np.zeros((601,2))
        for k in range(600):envelope[k+1]=envelope[k]+7*abs(impulse);impulse=system[0]@impulse
        for i,s in enumerate(scenarios):
            branch=plan['branches'][i];indices=np.r_[np.arange(branch),np.arange(offset,offset+n-branch)];offset+=n-branch;u=x[indices]
            assert max(abs(u))<=5+1e-7
            d=np.array([s['amplitude'] if s['start']-1e-12<=k*dt<s['start']+s['width']-1e-12 else 0. for k in range(n+1)])
            states=dlsim(system,np.r_[u,0.]+d,x0=[0.,0.])[1];base=plan['states'][i];recorded=x[base+np.arange(1202)].reshape(601,2)
            error=float(np.max(abs(states-recorded)));max_physics=max(max_physics,error);assert error<1e-7
            assert np.max(abs(recorded)-envelope)<1e-7
            true=float(np.sum((.5-states[25:600,0])**2));max_true=max(max_true,true);trajectories.append(u)
            if plan.get('with_action_variation_constraint'):assert sum(abs(np.diff(u[25:])))<=115+1e-6
            state_bounds=bounds[base:base+1202].reshape(601,2,2)
            np.testing.assert_allclose(state_bounds[:,:,0],-envelope,atol=1e-10,rtol=1e-10);np.testing.assert_allclose(state_bounds[:,:,1],envelope,atol=1e-10,rtol=1e-10)
        for i in range(len(trajectories)):
            for j in range(i):
                prefix=min(plan['branches'][i],plan['branches'][j]);np.testing.assert_allclose(trajectories[i][:prefix],trajectories[j][:prefix],atol=1e-12,rtol=0)
        result=dict(folder=folder.relative_to(ROOT).as_posix(),verified=True,branches=len(scenarios),dual_lower=lower,
            lower_nrmse=math.sqrt(max(0.,lower)*dt/11.5)/.5,relaxed_solution_true_worst_nrmse=math.sqrt(max_true*dt/11.5)/.5,
            max_independent_physical_error=max_physics,nonanticipative_prefix_verified=True,with_action_variation_constraint=plan.get('with_action_variation_constraint',False))
        results.append(result);print(json.dumps(result),flush=True)
    qps=[]
    for root in ('preview-oracle','preview-reserve-oracle'):
        folder=ROOT/f'outputs/{root}-2026-11-03';records=read(folder/'results.json');largest=0.
        for r in records:
            if root=='preview-oracle':
                n=len(r['control_plus']);system=cont2discrete((np.array([[0.,1.],[-8.,-1.2]]),np.array([[0.],[2.]]),np.eye(2),np.zeros((2,1))),.02)
                assert r['control_plus'][:r['common_prefix_samples']]==r['control_minus'][:r['common_prefix_samples']]
                d=np.array([2. if 1.2-1e-12<=k*.02<1.2+r['width_s']-1e-12 else 0. for k in range(n)])
                for name,sign in (('plus',1),('minus',-1)):
                    u=np.array(r['control_'+name]);assert max(abs(u))<=5+1e-8;y=dlsim(system,u+sign*d,x0=[0.,0.])[1][:,0]
                    error=float(max(abs(y-np.array(r['output_'+name]))));largest=max(largest,error);assert error<1e-9
                assert r['convex_support_lower_objective']<=r['feasible_weighted_objective']+1e-7
            else:
                n=len(r['inputs']);system=cont2discrete((np.array([[0.,1.],[-8.,-1.2]]),np.array([[0.],[2.]]),np.eye(2),np.zeros((2,1))),.02)
                d=np.array([-2. if k*.02<2.4-1e-12 else 0. for k in range(n)]);y=dlsim(system,np.array(r['inputs'])+d,x0=[.5+r['reserve'],0.])[1][:,0]
                error=float(max(abs(y-np.array(r['outputs']))));largest=max(largest,error);assert error<1e-9
                assert r['class_specific_nrmse_lower_bound']<=r['feasible_relaxed_nrmse']+1e-7
        qps.append(dict(folder=folder.relative_to(ROOT).as_posix(),problems=len(records),max_physical_replay_error=largest,scope='Scoped planning/conditional bounds, not deployed feedback'))
    result=dict(passed=True,lp_results=results,qp_results=qps,unconverged_not_used=sum(not r['verified'] for r in results),scope='Independent saved matrix/dual, reachability box, nonanticipativity and physical trajectory checks; optimistic planning does not certify deployed performance')
    (OUT/'receipt.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
if __name__=='__main__':main()
