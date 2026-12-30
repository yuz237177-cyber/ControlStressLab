"""A paired causal-information lower bound, valid even with reference preview."""
import hashlib,itertools,json,math,shutil
from pathlib import Path
import numpy as np
from scipy.signal import cont2discrete
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'outputs/preview-information-bound-2026-11-03';SOURCE=ROOT/'outputs/nominal-feedback-2026-11-03/nominal_feedback/validation'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
def bound(delay,limit,width):
    dt=.02;m=.5;ad,bd,*_=cont2discrete((np.array([[0.,1.],[-4/m,-.6/m]]),np.array([[0.],[1/m]]),np.eye(2),np.zeros((2,1))),dt)
    x=np.zeros(2);rows=[];markov=[]
    for k in range(200):
        t=k*dt
        if k and x[0]<=0:break
        w=0. if t<delay-1e-12 else -limit;d=2. if t<width-1e-12 else 0.
        rows.append(dict(time_since_pulse_s=t,half_difference_output=float(x[0]),half_difference_velocity=float(x[1]),relaxed_half_input=w,half_disturbance=d))
        markov.append(float((np.linalg.matrix_power(ad,k)@bd)[0,0]));x=ad@x+bd[:,0]*(w+d)
    else:raise AssertionError('Envelope did not cross within diagnostic range')
    assert min(markov)>0 and k*dt<math.pi/math.sqrt(4/m-(.6/(2*m))**2)
    energy=math.fsum(r['half_difference_output']**2*dt for r in rows)
    return dict(delay_s=delay,input_limit=limit,pulse_width_s=width,first_nonpositive_sample_s=k*dt,partial_energy=energy,
        pair_worst_nrmse_lower_bound=math.sqrt(energy/11.5)/.5,minimum_markov=min(markov),rows=rows)
def main():
    if OUT.exists():raise FileExistsError(OUT)
    OUT.mkdir();(OUT/'figures').mkdir();(OUT/'protocol.md').write_bytes((ROOT/'docs/PREVIEW_INFORMATION_BOUND_PROTOCOL.md').read_bytes());(OUT/'runner-source.py').write_bytes(Path(__file__).read_bytes())
    records=read(SOURCE/'results.json');pairs=[]
    for width in (.6,2.4):
        rs=[r for r in records if r['candidate_id']==0 and r['family']=='boundary' and r['point']['plant.mass_kg']==.5 and r['point']['conditions.measurement_delay_s']==.3 and r['point']['disturbance.start_s']==1.2 and r['point']['disturbance.pulse_width_s']==width]
        assert len(rs)==2;rs.sort(key=lambda r:r['point']['disturbance.amplitude']);assert [r['point']['disturbance.amplitude'] for r in rs]==[-2.,2.]
        payloads=[read(SOURCE/r['input_file'])['payload'] for r in rs]
        assert {k:v for k,v in payloads[0].items() if k!='disturbance'}=={k:v for k,v in payloads[1].items() if k!='disturbance'}
        assert all(a==-b for a,b in zip(payloads[0]['disturbance'],payloads[1]['disturbance']))
        pairs.append(dict(cases=[r['case_id'] for r in rs],input_files=[r['input_file'] for r in rs],input_file_sha256=[sha(SOURCE/r['input_file']) for r in rs],bound=bound(.3,5.,width)))
    sensitivity=[bound(d,u,w) for d,u,w in itertools.product((.1,.16,.2,.24,.26,.28,.3),(5.,6.,7.,8.,10.),(.6,2.4))]
    result=dict(target=.05,reference_preview_allowed=True,disturbance_preview_allowed=False,pairs=pairs,sensitivity=sensitivity,new_closed_loop_runs=0,
        scope='At least one original paired boundary input violates 5%, even with shared reference preview; relaxed causal half-difference lower bound, not an implementable controller')
    write(OUT/'summary.json',result)
    plt.rcParams.update({'font.size':11,'axes.titleweight':'bold','axes.labelweight':'bold'})
    fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained')
    for pair in pairs:
        r=pair['bound'];axes[0].plot([v['time_since_pulse_s'] for v in r['rows']],[v['half_difference_output'] for v in r['rows']],lw=2,label=f"Pulse width {r['pulse_width_s']} s")
    axes[0].axvline(.3,c='#aaa',ls='--',label='Optimistically allow detection');axes[0].set(xlabel='Time since unknown pulse / s',ylabel='Minimum positive half-output difference / m',title='Paired opposite disturbances\nReference preview changes only their common part');axes[0].legend(fontsize=8)
    bars=axes[1].bar(['0.6 s pulse','2.4 s pulse'],[100*p['bound']['pair_worst_nrmse_lower_bound'] for p in pairs],color='#647b92');axes[1].bar_label(bars,fmt='%.3f%%',padding=3);axes[1].axhline(5,c='#c0774d',ls='--',label='Required every case <= 5%');axes[1].set(ylabel='At least one paired case NRMSE lower bound / %',title='Original delay 0.3 s and input limit 5 N');axes[1].margins(y=.15);axes[1].legend(fontsize=8)
    for ax in axes:ax.grid(alpha=.15)
    for ext in ('png','svg'):fig.savefig(OUT/f'figures/paired-bound.{ext}',dpi=170);shutil.copyfile(OUT/f'figures/paired-bound.{ext}',ROOT/f'docs/design/five-percent-preview-paired-bound.{ext}')
    plt.close(fig)
    fig,ax=plt.subplots(figsize=(11,5),layout='constrained')
    for limit in (5.,6.,7.,8.,10.):
        rows=[r for r in sensitivity if r['input_limit']==limit and r['pulse_width_s']==2.4];ax.plot([r['delay_s'] for r in rows],[100*r['pair_worst_nrmse_lower_bound'] for r in rows],'o-',label=f'Input limit {limit} N')
    ax.axhline(5,c='#c0774d',ls='--');ax.set(xlabel='Measurement delay / s',ylabel='Necessary lower bound on worst paired NRMSE / %',title='Below 5% only means not excluded by this bound');ax.legend();ax.grid(alpha=.15)
    for ext in ('png','svg'):fig.savefig(OUT/f'figures/necessary-conditions.{ext}',dpi=170);shutil.copyfile(OUT/f'figures/necessary-conditions.{ext}',ROOT/f'docs/design/five-percent-preview-necessary-conditions.{ext}')
    plt.close(fig)
    print(json.dumps(dict(original_bounds=[p['bound']['pair_worst_nrmse_lower_bound'] for p in pairs],delay_sweep=[(r['delay_s'],r['pair_worst_nrmse_lower_bound']) for r in sensitivity if r['input_limit']==5 and r['pulse_width_s']==2.4],limit_sweep=[(r['input_limit'],r['pair_worst_nrmse_lower_bound']) for r in sensitivity if r['delay_s']==.3 and r['pulse_width_s']==2.4])))
if __name__=='__main__':main()
