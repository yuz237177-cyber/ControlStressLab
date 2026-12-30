"""Fixed-input equivalence (zero feedback runs) and two powered-likelihood feedbacks."""
import csv,json
from pathlib import Path
import numpy as np
from scipy.integrate import quad
from preview_tempered_pulse_mpc import PreviewTemperedPulseMPC
from preview_posterior_pulse_mpc import amplitude_integral
import study_preview_tenth_second as study
from controlstresslab.experiment import atomic_json,sha
def rows(p):
    with p.open(encoding='utf-8') as f:return list(csv.DictReader(f))
def main():
    out=study.ROOT/'outputs/preview-tempered-software-r2-2026-11-03'
    if out.exists():raise FileExistsError(out)
    out.mkdir();equivalence=[]
    version={p.relative_to(study.ROOT).as_posix():sha(p) for p in (Path(__file__),study.ROOT/'scripts/preview_tempered_pulse_mpc.py',study.ROOT/'scripts/preview_posterior_pulse_mpc.py')}
    atomic_json(out/'source-sha256.json',version)
    for name in version:
        target=out/'source'/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((study.ROOT/name).read_bytes())
    for i in range(2):
        folder=study.ROOT/f'outputs/preview-posterior-software-2026-11-03/case-{i}';raw=rows(folder/'trace.csv');log=rows(folder/'observer.csv')
        ctl=PreviewTemperedPulseMPC([float(r['reference']) for r in raw],likelihood_power=1.,no_pulse_prior=.5,move_weight=.0003,solver='bvls',solver_iterations=200)
        ctl.configure_sampling(.02,.1);error=0.
        for k,r in enumerate(raw[:-1]):
            request=ctl.command(float(r['reference']),float(r['measurement']),.02)
            error=max(error,abs(request-float(r['requested_input'])),*[abs(ctl._observer_log[-1][key]-float(log[k][key])) for key in ('estimated_output','estimated_velocity','estimated_disturbance')])
            ctl.observe_applied(float(r['applied_input']))
        assert error<1e-8;equivalence.append(dict(source_trace_sha256=sha(folder/'trace.csv'),maximum_error=error,controller_calls=len(raw)-1,new_feedback_runs=0))
    variance=.005**2/4;integrals=[];prior=quad(lambda x:np.exp(-x*x/8),-2,2)[0]
    for norm,dot in ((0.,0.),(1e-4,5e-5),(.1,.18),(.1,-.18),(.1,.23),(.1,-.23)):
        logz,mean=amplitude_integral(np.array([norm]),np.array([dot]),variance);peak=np.clip(dot/(norm+variance/4),-2,2)
        def ex(x):return (2*x*dot-x*x*norm)/(2*variance)-x*x/8
        # At a boundary peak the probability mass may occupy only 0.0002 N.
        # Rescale quadrature so that it cannot miss this thin boundary layer.
        width=min(np.sqrt(variance/(norm+variance/4)),variance/max(abs(dot)-2*(norm+variance/4),1e-300))
        lower=max(-50.,(-2-peak)/width);upper=min(50.,(2-peak)/width);top=ex(peak)
        den=quad(lambda t:np.exp(ex(peak+width*t)-top),lower,upper,epsabs=1e-12)[0]
        num=quad(lambda t:(peak+width*t)*np.exp(ex(peak+width*t)-top),lower,upper,epsabs=1e-12)[0]
        den*=width;num*=width
        assert abs(np.log(den)+top-np.log(prior)-logz[0])<1e-8 and abs(num/den-mean[0])<1e-8
        integrals.append(dict(norm=norm,dot=dot,log_factor=float(logz[0]),mean=float(mean[0])))
    atomic_json(out/'numerical-checks.json',dict(passed=True,equivalence=equivalence,integrals=integrals))
    oldout=study.OUT;oldclass=study.PreviewFastPulseMPC;study.OUT=out;study.PreviewFastPulseMPC=PreviewTemperedPulseMPC;results=[]
    try:
        for i,amp in enumerate((-2.,2.)):
            results.append(study.worker(dict(folder=str(out/f'case-{i}'),config=study.case(1.15,.1,amp,1.2,.6,249001,4.),family='software_causal_pair',
                candidate_id=0,case_index=i,method='preview',parameters=dict(likelihood_power=4.,no_pulse_prior=.1,move_weight=.0003,solver='bvls',solver_iterations=200))))
        for a,b in zip(rows(out/'case-0/trace.csv'),rows(out/'case-1/trace.csv')):
            if float(a['time_s'])<1.32-1e-12:assert a['requested_input']==b['requested_input']
        receipt=dict(passed=all(r['solver_unsuccessful_steps']==0 and r['maximum_projected_gradient']<=1e-7 for r in results),software_feedback_runs=2,
            fixed_input_replays=equivalence,integral_examples=6,results=results,source_sha256=version)
        atomic_json(out/'receipt.json',receipt);print(json.dumps({k:v for k,v in receipt.items() if k!='results'}),flush=True)
    finally:study.OUT=oldout;study.PreviewFastPulseMPC=oldclass
if __name__=='__main__':main()
