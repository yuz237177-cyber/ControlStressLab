"""Audit the new strict goal and a scoped actuator-limited startup lower bound."""
import csv,json,math,shutil
from pathlib import Path
import numpy as np
from scipy.signal import cont2discrete
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'outputs/five-percent-feasibility-2026-11-03'
SOURCE=ROOT/'outputs/nominal-feedback-2026-11-03/nominal_feedback/validation'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
def main():
    if OUT.exists():raise FileExistsError(OUT)
    OUT.mkdir();(OUT/'figures').mkdir();(OUT/'protocol.md').write_bytes((ROOT/'docs/FIVE_PERCENT_FEASIBILITY_PROTOCOL.md').read_bytes());(OUT/'runner-source.py').write_bytes(Path(__file__).read_bytes())
    rows=[]
    for mass in (.5,.825,1.15,1.475,1.8):
        a=np.array([[0.,1.],[-4/mass,-.6/mass]]);b=np.array([[0.],[1/mass]])
        ad,bd,*_=cont2discrete((a,b,np.eye(2),np.zeros((2,1))),.02);x=np.zeros(2);states=[];markov=[];k=0
        while x[0]<.5:
            states.append(dict(time_since_step_s=k*.02,output=float(x[0]),velocity=float(x[1]),lower_error=.5-float(x[0])))
            markov.append(float((np.linalg.matrix_power(ad,k)@bd)[0,0]));x=ad@x+bd[:,0]*5;k+=1
        assert k*.02<=.7 and min(markov)>0
        energy=math.fsum(v['lower_error']**2*.02 for v in states)
        rows.append(dict(mass_kg=mass,first_sample_reaching_reference_s=k*.02,partial_squared_error_energy=energy,
            sampled_nrmse_lower_bound=math.sqrt(energy/11.5)/.5,min_relevant_markov=min(markov),states=states))
    actual=[]
    for r in read(SOURCE/'results.json'):
        if r['candidate_id']!=1:continue
        with (SOURCE/r['trace_file']).open(encoding='utf-8') as f:trace=list(csv.DictReader(f))
        window=[v for v in trace if float(v['time_s'])>=.5-1e-12 and float(v['interval_s'])>0]
        duration=math.fsum(float(v['interval_s']) for v in window)
        value=math.sqrt(math.fsum((float(v['reference'])-float(v['output']))**2*float(v['interval_s']) for v in window)/duration)/r['reference_scale']
        assert math.isclose(value,r['metrics']['normalized_rmse'],rel_tol=1e-10,abs_tol=1e-11)
        actual.append(dict(case_id=r['case_id'],family=r['family'],nrmse=value,passes_5_percent=value<=.05,trace_file=r['trace_file']))
    assert len(actual)==160
    summary=dict(target_nrmse=.05,evaluation_start_s=.5,evaluation_end_s=12.,input_limit=5.,reference_scale=.5,
        startup_bounds=rows,current_saved_cases=actual,current_passed=sum(v['passes_5_percent'] for v in actual),
        current_min_nrmse=min(v['nrmse'] for v in actual),current_max_nrmse=max(v['nrmse'] for v in actual),
        new_closed_loop_runs=0,scope='Startup lower bound only for zero physical state at step arrival, no advance motion; saved noisy trials independently rescored separately; not general impossibility with preview')
    write(OUT/'summary.json',summary)
    plt.rcParams.update({'font.size':11,'axes.titleweight':'bold','axes.labelweight':'bold'})
    fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained')
    for r in rows:axes[0].plot([v['time_since_step_s'] for v in r['states']],[v['output'] for v in r['states']],label=f"m={r['mass_kg']} kg",lw=2)
    axes[0].axhline(.5,c='#aaa',ls='--');axes[0].set(xlabel='Time since step arrival / s',ylabel='Largest reachable output / m',title='Ideal immediate maximum input 5 N\nZero state at step arrival');axes[0].legend(fontsize=8)
    bars=axes[1].bar([str(r['mass_kg']) for r in rows],[100*r['sampled_nrmse_lower_bound'] for r in rows],color='#647b92');axes[1].bar_label(bars,fmt='%.2f%%',padding=3);axes[1].axhline(5,c='#c0774d',ls='--',label='Requested 5%');axes[1].set(xlabel='Physical mass / kg',ylabel='NRMSE lower bound over 11.5 s / %',title='Only startup counted; all later error set to zero');axes[1].legend();axes[1].margins(y=.15)
    for ax in axes:ax.grid(alpha=.15)
    for ext in ('png','svg'):fig.savefig(OUT/f'figures/startup-bound.{ext}',dpi=170);shutil.copyfile(OUT/f'figures/startup-bound.{ext}',ROOT/f'docs/design/five-percent-startup-bound.{ext}')
    plt.close(fig)
    fig,ax=plt.subplots(figsize=(12,5),layout='constrained');ax.plot(np.arange(1,161),sorted(100*v['nrmse'] for v in actual),c='#168775',lw=2);ax.axhline(5,c='#c0774d',ls='--',label='New 5% goal');ax.set(xlabel='Saved fresh input ordered by NRMSE',ylabel='Current preset NRMSE / %',title='160 previously saved noisy trials; re-score only, no new runs');ax.legend();ax.grid(alpha=.15)
    for ext in ('png','svg'):fig.savefig(OUT/f'figures/current-rescore.{ext}',dpi=170);shutil.copyfile(OUT/f'figures/current-rescore.{ext}',ROOT/f'docs/design/five-percent-current-rescore.{ext}')
    plt.close(fig);print(json.dumps(dict(bounds=[(r['mass_kg'],r['sampled_nrmse_lower_bound']) for r in rows],current_passed=summary['current_passed'],minimum=summary['current_min_nrmse'],maximum=summary['current_max_nrmse'])))
if __name__=='__main__':main()
