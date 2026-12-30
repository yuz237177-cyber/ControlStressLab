"""Two causal closed-loop checks and independent reconstruction of sampled MHE QPs."""
import csv,json,sys
from pathlib import Path
import numpy as np
from scipy.linalg import solve_discrete_are,toeplitz
from scipy.signal import cont2discrete
from preview_force_tv_mhe_mpc import PreviewForceTVMHEMPC
import study_preview_tenth_second as study
from controlstresslab.experiment import atomic_json,sha

def check_qp(folder):
    def rows(p):
        with p.open(encoding='utf-8') as f:return list(csv.DictReader(f))
    raw=rows(folder/'trace.csv');logs=rows(folder/'observer.csv');checked=0;worst=0.
    for k,v in enumerate(logs):
        if not v.get('mhe_primal'):continue
        mass=float(v['estimated_mass']);lo=int(v['window_start']);end=int(v['window_end']);n=end-lo;size=n+2;diffn=n-1
        a,b,*_=cont2discrete((np.array([[0.,1.,0.],[-4/mass,-.6/mass,1/mass],[0.,0.,0.]]),np.array([[0.],[1/mass],[0.]]),
            np.array([[1.,0.,0.]]),np.zeros((1,1))),.02)
        cov=solve_discrete_are(a.T,np.array([[1.,0.,0.]]).T,np.diag([1e-10,1e-8,.1**2]),np.array([[.005**2]]))
        powers=np.array([np.linalg.matrix_power(a[:2,:2],j) for j in range(n+1)]);f=powers[:,0,:]
        impulse=np.r_[0.,[(powers[j]@b[:2,0])[0] for j in range(n)]];g=toeplitz(impulse,np.zeros(n));scale=np.diag([.01,.1])
        design=np.column_stack((f@scale,g));arrival=np.zeros((3,size));arrival[:2,:2]=scale;arrival[2,2]=1.
        prior=np.array([float(v[t]) for t in ('arrival_output','arrival_velocity','arrival_force')]);delay=k-end
        obs=np.array([float(raw[j+delay]['measurement']) for j in range(lo,end+1)]);u=np.array([float(raw[j]['applied_input']) for j in range(lo,end)])
        residual=obs-f@prior[:2]-g@u;weight=.005**2*np.linalg.inv(cov);center=np.array([0.,0.,prior[2]])
        h=design.T@design+arrival.T@weight@arrival;linear=-design.T@residual-arrival.T@weight@center
        p=np.zeros((size+diffn,size+diffn));p[:size,:size]=h+h.T;q=np.r_[2*linear,np.full(diffn,2*.005**2)]
        active=(np.arange(lo,end)*.02>=1.2-1e-12)&(np.arange(lo,end)*.02<10.2-1e-12)
        select=np.zeros((n,len(q)));select[:,2:2+n]=np.eye(n);fixed=select[~active];free=select[active]
        diff=np.zeros((diffn,len(q)));diff[:,2:2+n]=np.diff(np.eye(n),axis=0);diff[:,size:]=-np.eye(diffn)
        negative=diff.copy();negative[:,2:2+n]*=-1
        matrix=np.vstack((fixed,free,-free,diff,negative));bound=np.r_[np.zeros(len(fixed)),np.full(2*len(free),2.),np.zeros(2*diffn)]
        x=np.array(json.loads(v['mhe_primal']));z=np.array(json.loads(v['mhe_dual']));slack=matrix@x-bound;nf=len(fixed)
        kkt=max(float(max(abs(slack[:nf]),default=0.)),float(max(slack[nf:])),float(max(-z[nf:])),float(max(abs(p@x+q+matrix.T@z))),float(max(abs(z[nf:]*slack[nf:]))),0.)
        assert kkt<=1e-7 and abs(kkt-float(v['mhe_KKT_residual']))<1e-10
        state=prior[:2]+scale@x[:2]
        for j,uj in enumerate(u):state=a[:2,:2]@state+b[:2,0]*(uj+x[2+j])
        assert max(abs(state-np.array([float(v['observed_output']),float(v['observed_velocity'])])))<1e-10
        checked+=1;worst=max(worst,kkt)
    return dict(sampled_MHE_QPs=checked,maximum_independent_KKT=worst)

def main():
    out=study.ROOT/'outputs/preview-force-tv-mhe-software-2026-11-03'
    if '--review-existing' in sys.argv:
        if (out/'receipt.json').exists():raise FileExistsError(out/'receipt.json')
        results=[study.read(out/f'case-{i}/result.json') for i in range(2)]
        checks=[check_qp(out/f'case-{i}') for i in range(2)]
        with (out/'case-0/trace.csv').open(encoding='utf-8') as f:a=list(csv.DictReader(f))
        with (out/'case-1/trace.csv').open(encoding='utf-8') as f:b=list(csv.DictReader(f))
        prefix=[k for k,v in enumerate(a[:-1]) if float(v['time_s'])<=1.30+1e-12]
        for k in prefix:assert a[k]['measurement']==b[k]['measurement'] and a[k]['requested_input']==b[k]['requested_input']
        atomic_json(out/'receipt.json',dict(passed=all(r['solver_unsuccessful_steps']==0 and r['maximum_projected_gradient']<=1e-7 for r in results),
            software_feedback_runs=2,new_feedback_runs_during_review=0,causal_prefix_s=1.30,checks=checks,results=results,
            initial_check_failure='Checker included t=1.32, the first arrival of a force-affected t=1.22 output. Correct unchanged observation prefix ends at 1.30.',
            original_source_sha256=study.read(out/'source-sha256.json'),corrected_checker_sha256=sha(Path(__file__)),
            accuracy_is_not_qualification_of_4s_software_examples=True))
        print('REVIEWED',json.dumps(checks),flush=True);return
    if out.exists():raise FileExistsError(out)
    out.mkdir();version={p.relative_to(study.ROOT).as_posix():sha(p) for p in (Path(__file__),study.ROOT/'scripts/preview_force_tv_mhe_mpc.py')}
    atomic_json(out/'source-sha256.json',version)
    for name in version:
        target=out/'source'/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((study.ROOT/name).read_bytes())
    oldout=study.OUT;oldclass=study.PreviewFastPulseMPC;study.OUT=out;study.PreviewFastPulseMPC=PreviewForceTVMHEMPC
    results=[];checks=[]
    try:
        for i,amp in enumerate((-2.,2.)):
            folder=out/f'case-{i}'
            job=dict(folder=str(folder),config=study.case(1.15,.1,amp,1.2,.6,246001,4.),family='software_causal_pair',
                candidate_id=0,case_index=i,method='preview',parameters=dict(force_tv_weight=2.,force_sigma=.1,move_weight=.0001,solver='bvls',solver_iterations=200))
            results.append(study.worker(job));checks.append(check_qp(folder));print(i,results[-1]['solver_unsuccessful_steps'],checks[-1],flush=True)
        with (out/'case-0/trace.csv').open(encoding='utf-8') as f:a=list(csv.DictReader(f))
        with (out/'case-1/trace.csv').open(encoding='utf-8') as f:b=list(csv.DictReader(f))
        prefix=[k for k,v in enumerate(a[:-1]) if float(v['time_s'])<=1.30+1e-12]
        for k in prefix:assert a[k]['requested_input']==b[k]['requested_input']
        atomic_json(out/'receipt.json',dict(passed=all(r['solver_unsuccessful_steps']==0 and r['maximum_projected_gradient']<=1e-7 for r in results),
            software_feedback_runs=2,causal_prefix_s=1.30,checks=checks,results=results,source_sha256=version,
            accuracy_is_not_qualification_of_4s_software_examples=True))
    finally:study.OUT=oldout;study.PreviewFastPulseMPC=oldclass
if __name__=='__main__':main()
