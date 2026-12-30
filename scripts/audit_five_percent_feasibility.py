"""Independent closed-form/DOP853 verification of the scoped startup bound."""
import csv,json,math
from pathlib import Path
import numpy as np
from scipy.integrate import solve_ivp,quad
from scipy.optimize import brentq
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'outputs/five-percent-feasibility-2026-11-03'
SOURCE=ROOT/'outputs/nominal-feedback-2026-11-03/nominal_feedback/validation'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def main():
    target=OUT/'independent-audit.json'
    if target.exists():raise FileExistsError(target)
    result=read(OUT/'summary.json');bounds=[];max_error=0.
    for r in result['startup_bounds']:
        m=r['mass_kg'];a=.6/(2*m);w=math.sqrt(4/m-a*a)
        def output(t):return 5/4*(1-math.exp(-a*t)*(math.cos(w*t)+a/w*math.sin(w*t)))
        cross=brentq(lambda t:output(t)-.5,0,.7,xtol=1e-14)
        assert cross<.7 and cross<math.pi/w
        ts=np.array([s['time_since_step_s'] for s in r['states']]);analytic=np.array([output(t) for t in ts])
        ode=solve_ivp(lambda t,z:[z[1],(5-.6*z[1]-4*z[0])/m],(0,.7),[0,0],method='DOP853',rtol=1e-12,atol=1e-14,dense_output=True)
        assert ode.success;error=float(max(abs(ode.sol(ts)[0]-analytic)));max_error=max(max_error,error)
        assert error<1e-10 and max(abs(analytic-np.array([s['output'] for s in r['states']])))<1e-10
        sampled=math.sqrt(math.fsum((.5-y)**2*.02 for y in analytic)/11.5)/.5
        continuous=math.sqrt(quad(lambda t:(.5-output(t))**2,0,cross,epsabs=1e-13)[0]/11.5)/.5
        assert math.isclose(sampled,r['sampled_nrmse_lower_bound'],abs_tol=1e-11) and sampled>.05
        bounds.append(dict(mass_kg=m,first_crossing_s=cross,positive_impulse_kernel_until_s=math.pi/w,sampled_lower_bound=sampled,continuous_lower_bound=continuous))
    metrics={}
    for r in read(SOURCE/'results.json'):
        if r['candidate_id']!=1:continue
        with (SOURCE/r['trace_file']).open(encoding='utf-8') as f:rows=list(csv.DictReader(f))
        window=[v for v in rows if float(v['time_s'])>=.5-1e-12 and float(v['interval_s'])>0]
        metrics[r['case_id']]=math.sqrt(sum((float(v['reference'])-float(v['output']))**2*float(v['interval_s']) for v in window)/sum(float(v['interval_s']) for v in window))/.5
    assert len(metrics)==160
    for r in result['current_saved_cases']:assert math.isclose(metrics[r['case_id']],r['nrmse'],abs_tol=1e-11)
    receipt=dict(passed=True,independent_method='closed form + DOP853 + quadrature; independent CSV scoring',bounds=bounds,max_ode_output_error=max_error,
        rescored_cases=160,passed_5_percent=sum(v<=.05 for v in metrics.values()),scope='Conditional zero-state no-advance-motion startup bound; no claim for preview or arbitrary pre-step motion',new_closed_loop_runs=0)
    target.write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(receipt))
if __name__=='__main__':main()
