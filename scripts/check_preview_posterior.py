"""Independent quadrature of amplitude integrals plus two causal software feedbacks."""
import csv,json,math
from pathlib import Path
import numpy as np
from scipy.integrate import quad
from preview_posterior_pulse_mpc import amplitude_integral,PreviewPosteriorPulseMPC
import study_preview_tenth_second as study
from controlstresslab.experiment import atomic_json,sha
def main():
    out=study.ROOT/'outputs/preview-posterior-software-2026-11-03'
    if out.exists():raise FileExistsError(out)
    out.mkdir();version={p.relative_to(study.ROOT).as_posix():sha(p) for p in (Path(__file__),study.ROOT/'scripts/preview_posterior_pulse_mpc.py')}
    atomic_json(out/'source-sha256.json',version)
    for name in version:
        target=out/'source'/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((study.ROOT/name).read_bytes())
    values=[];variance=.005**2;prior=quad(lambda x:math.exp(-x*x/8),-2,2,epsabs=1e-12)[0]
    for norm,dot in ((0.,0.),(1e-4,5e-5),(.1,.18),(.1,-.18),(.1,.23),(.1,-.23)):
        logz,mean=amplitude_integral(np.array([norm]),np.array([dot]),variance);peak=np.clip(dot/(norm+variance/4),-2,2)
        def exponent(x):return (2*x*dot-x*x*norm)/(2*variance)-x*x/8
        top=exponent(peak);den=quad(lambda x:math.exp(exponent(x)-top),-2,2,epsabs=1e-12,points=[peak])[0]
        num=quad(lambda x:x*math.exp(exponent(x)-top),-2,2,epsabs=1e-12,points=[peak])[0]
        independent=math.log(den)+top-math.log(prior)
        assert abs(independent-logz[0])<1e-8 and abs(num/den-mean[0])<1e-8,(norm,dot,independent,logz,num/den,mean)
        values.append(dict(norm=norm,dot=dot,log_factor=float(logz[0]),posterior_mean=float(mean[0]),quadrature_log_factor=independent,quadrature_mean=num/den))
    atomic_json(out/'quadrature-checks.json',dict(passed=True,cases=values));oldout=study.OUT;oldclass=study.PreviewFastPulseMPC
    study.OUT=out;study.PreviewFastPulseMPC=PreviewPosteriorPulseMPC;results=[]
    try:
        for i,amp in enumerate((-2.,2.)):
            results.append(study.worker(dict(folder=str(out/f'case-{i}'),config=study.case(1.15,.1,amp,1.2,.6,247001,4.),
                family='software_causal_pair',candidate_id=0,case_index=i,method='preview',
                parameters=dict(no_pulse_prior=.5,move_weight=.0003,solver='bvls',solver_iterations=200))))
            print(i,results[-1]['nrmse'],results[-1]['input_variation_rate'],flush=True)
        def rows(p):
            with p.open(encoding='utf-8') as f:return list(csv.DictReader(f))
        a=rows(out/'case-0/trace.csv');b=rows(out/'case-1/trace.csv')
        for x,y in zip(a,b):
            if float(x['time_s'])<1.32-1e-12:assert x['requested_input']==y['requested_input']
        atomic_json(out/'receipt.json',dict(passed=all(r['solver_unsuccessful_steps']==0 and r['maximum_projected_gradient']<=1e-7 for r in results),
            software_feedback_runs=2,quadrature_examples=6,results=results,source_sha256=version,causal_prefix_s=1.30,
            performance_is_not_qualification_of_4s_software_examples=True))
    finally:study.OUT=oldout;study.PreviewFastPulseMPC=oldclass
if __name__=='__main__':main()
