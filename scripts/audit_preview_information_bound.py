"""Independently verify a paired-information bound using piecewise DOP853."""
import hashlib,json,math
from pathlib import Path
import numpy as np
from scipy.integrate import solve_ivp
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'outputs/preview-information-bound-2026-11-03';SOURCE=ROOT/'outputs/nominal-feedback-2026-11-03/nominal_feedback/validation'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def main():
    target=OUT/'independent-audit.json'
    if target.exists():raise FileExistsError(target)
    summary=read(OUT/'summary.json');maximum=0.;bounds=[]
    for r in [p['bound'] for p in summary['pairs']]+summary['sensitivity']:
        end=r['first_nonpositive_sample_s'];delay=r['delay_s'];width=r['pulse_width_s'];limit=r['input_limit'];m=.5
        assert end<math.pi/math.sqrt(4/m-(.6/(2*m))**2)
        points=sorted({0.,end,*[t for t in (delay,width) if 0<t<end]});state=np.zeros(2);outputs={}
        ts=np.array([s['time_since_pulse_s'] for s in r['rows']])
        for lo,hi in zip(points,points[1:]):
            mid=(lo+hi)/2;force=(0. if mid<delay else -limit)+(2. if mid<width else 0.)
            sol=solve_ivp(lambda t,z:[z[1],(force-.6*z[1]-4*z[0])/m],(lo,hi),state,method='DOP853',rtol=1e-12,atol=1e-14,dense_output=True)
            assert sol.success
            for t in ts[(ts>=lo-1e-12)&(ts<=hi+1e-12)]:outputs[round(t,10)]=float(sol.sol(t)[0])
            state=sol.y[:,-1]
        error=max(abs(outputs[round(s['time_since_pulse_s'],10)]-s['half_difference_output']) for s in r['rows']);maximum=max(maximum,error);assert error<1e-10
        energy=math.fsum(outputs[round(t,10)]**2*.02 for t in ts);value=math.sqrt(energy/11.5)/.5
        assert math.isclose(value,r['pair_worst_nrmse_lower_bound'],abs_tol=1e-10)
        bounds.append(value)
    for p in summary['pairs']:
        inputs=[]
        for name,h in zip(p['input_files'],p['input_file_sha256']):
            path=SOURCE/name;assert hashlib.sha256(path.read_bytes()).hexdigest()==h;inputs.append(read(path)['payload'])
        assert {k:v for k,v in inputs[0].items() if k!='disturbance'}=={k:v for k,v in inputs[1].items() if k!='disturbance'}
        assert all(a==-b for a,b in zip(inputs[0]['disturbance'],inputs[1]['disturbance']))
        assert p['bound']['pair_worst_nrmse_lower_bound']>.05
    receipt=dict(passed=True,base_pairs=2,sensitivity_cases=len(summary['sensitivity']),max_ode_output_difference=maximum,
        original_pair_lower_bounds=bounds[:2],original_input_pairs_have_common_reference_noise_initial_state=True,
        positive_kernel_condition_checked=True,reference_preview_does_not_remove_half_difference_bound=True,
        scope='Original paired synthetic model, bounded actual inputs, common information and unknown disturbance sign; necessary bound only, not a hardware claim')
    target.write_text(json.dumps(receipt,indent=2),encoding='utf-8');print(json.dumps(receipt))
if __name__=='__main__':main()
