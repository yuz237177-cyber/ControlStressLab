"""Save rejected structures, matrix counterexamples and the retained regression."""
import csv,html,json,math,shutil,sys
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from controlstresslab.compensation_model import linearize
OUT=ROOT/'outputs/filtered-predictor-2026-11-02';PHASE=OUT/'filtered_smith_dob'
SOURCE=ROOT/'outputs/pid-observer-reference-2026-11-02/joint_reference_followup/validation'
COLORS=('#647b92','#198675','#c36c50')
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
def trace(root,r):
    with (root/r['trace_file']).open(encoding='utf-8') as f:
        return [{k:float(v) if v else np.nan for k,v in row.items() if k not in ('action_taken','transition_completed')} for row in csv.DictReader(f)]
def main():
    assert read(OUT/'selection-recovery-audit.json')['passed'] and read(PHASE/'independent-audit.json')['passed']
    if (OUT/'figures').exists():raise FileExistsError(OUT/'figures')
    (OUT/'figures').mkdir();plan=read(OUT/'plan.json');screens=read(PHASE/'linear-screen.json')['candidates'];candidates=plan['phases'][0]['candidates'];velocity=read(ROOT/'outputs/predictor-velocity-review-2026-11-02/analysis.json')
    rejected=[s for s in screens if s['candidate_id']];assert len(rejected)==48 and all(not s['schur_passed'] for s in rejected)
    assert all(s['points'][-1]['mass_kg']==1.8 and s['points'][-1]['delay_s']==.3 for s in rejected)
    closest=min(rejected,key=lambda s:s['points'][-1]['spectral_radius']);cid=closest['candidate_id'];models=[]
    for candidateid,label in ((0,'baseline'),(cid,'closest_rejected_corner')):
        c=json.loads(json.dumps(plan['active']['base']));c['controllers'][1]['parameters']=candidates[candidateid]['parameters'];c['plant']['mass_kg']=1.8;c['conditions']['measurement_delay_s']=.3
        models.append(dict(candidate_id=candidateid,role=label,plant=c['plant'],model=linearize(c)))
    write(OUT/'failure-models.json',dict(entries=models,scope='Matched plant/delay; complete internal steady linear models, not nonlinear closed-loop simulations'))
    figures=[];plt.rcParams.update({'font.size':11,'axes.titleweight':'bold','axes.labelweight':'bold'})
    def save(fig,name):
        for ax in fig.axes:ax.grid(alpha=.15)
        for ext in ('png','svg'):
            p=OUT/f'figures/{name}.{ext}';fig.savefig(p,dpi=170);dst=ROOT/f'docs/design/filtered-predictor-{name}.{ext}'
            if dst.exists():raise FileExistsError(dst)
            shutil.copyfile(p,dst)
        figures.append(name);plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained')
    x=np.arange(2)
    for i,(key,label) in enumerate((('mean_finite_difference_mse','Current filtered finite difference'),('mean_observer_velocity_mse','Filtered observer velocity'))):
        bars=axes[0].bar(x+(i-.5)*.34,[velocity['cohorts'][c][key] for c in ('all','remaining')],.34,color=COLORS[i],label=label);axes[0].bar_label(bars,fmt='%.4f',padding=3)
    axes[0].set_xticks(x,['All 160 saved cases','Remaining 46']);axes[0].set_title('Offline velocity error against equally filtered truth');axes[0].set_ylabel('MSE / (m/s)^2');axes[0].legend(fontsize=8)
    bars=axes[1].bar(['Proposed','Schur','Decay floor','New accepted'],[49,1,1,0],color=['#647b92','#8d9fa8','#bc9154','#198675']);axes[1].bar_label(bars,padding=3);axes[1].set_title('Only the existing baseline passed\nFirst three counts include baseline',fontsize=11);axes[1].margins(y=.15);save(fig,'diagnosis-screen')
    fig,ax=plt.subplots(figsize=(11,5),layout='constrained')
    for index,w in enumerate((.5,1.)):
        for t in (0.,.05,.1,.2):
            rs=[s for s in rejected if candidates[s['candidate_id']]['parameters']['smith_prediction_weight']==w and candidates[s['candidate_id']]['parameters']['smith_filter_s']==t]
            xx=t+(-.002 if index==0 else .002);ax.scatter([xx]*len(rs),[s['points'][-1]['spectral_radius'] for s in rs],c=COLORS[index],alpha=.6,s=30,label=f'Smith weight {w}' if t==0 else None)
    ax.axhline(1,c=COLORS[2],ls='--',label='Schur boundary');ax.set(xlabel='Residual filter time / s',ylabel='Spectral radius at the failing corner',title='All 48 new combinations fail at mass 1.8 kg, sensor delay 0.3 s');ax.legend();save(fig,'failing-corner')
    fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained');circle=np.exp(1j*np.linspace(0,2*np.pi,400))
    for ax in axes:ax.plot(circle.real,circle.imag,'--',c='#aaa')
    for i,e in enumerate(models):
        poles=np.linalg.eigvals(np.array(e['model']['closed']['A']))
        for ax in axes:ax.scatter(poles.real,poles.imag,c=COLORS[i],s=24,alpha=.65,label=e['role'])
    axes[0].set(xlim=(-1.1,1.1),ylim=(-1.1,1.1),xlabel='Real',ylabel='Imaginary',title='Complete internal poles');axes[0].legend(fontsize=8)
    axes[1].set(xlim=(.97,1.006),ylim=(-.1,.1),xlabel='Real',ylabel='Imaginary',title='Near the unit circle');save(fig,'internal-poles')
    fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained')
    for i,e in enumerate(models):
        a=np.array(e['model']['closed']['A']);co=np.array(e['model']['closed']['C']);poles,vectors=np.linalg.eig(a);order=np.argsort(abs(poles))[::-1]
        j=next(j for j in order if abs(vectors[0,j])>1e-10);v=vectors[:,j]*np.exp(-1j*np.angle(vectors[0,j]));state=v.real*.001/v.real[0];ys=[];us=[]
        for _ in range(3001):value=co@state;ys.append(value[0]);us.append(value[1]);state=a@state
        time=np.arange(len(ys))*.02;axes[0].plot(time,ys,c=COLORS[i],label=e['role']);axes[1].plot(time,us,c=COLORS[i])
    axes[0].set(xlabel='Time / s',ylabel='Output deviation / m',title='Each model uses its own dominant mode\nInitial physical output = 0.001 m',);axes[0].legend(fontsize=8);axes[1].set(xlabel='Time / s',ylabel='Linear requested input / N',title='Unsaturated linear-mode calculation\nNot a new nonlinear closed-loop run');save(fig,'local-mode')
    original=read(SOURCE/'results.json');source_before={r['stimulus_sha256']:r for r in original if r['candidate_id']==0};regress=[r for r in original if r['candidate_id']==1 and r['issues'] and not source_before[r['stimulus_sha256']]['issues']];assert len(regress)==1
    after=regress[0];before=source_before[after['stimulus_sha256']];energies=[];fig,axes=plt.subplots(3,1,figsize=(12,9),sharex=True,layout='constrained')
    for i,r in enumerate((before,after)):
        rows=trace(SOURCE,r);t=[v['time_s'] for v in rows];start=r['run_config']['disturbance']['start_s'];stop=start+r['run_config']['disturbance']['pulse_width_s']
        parts={k:sum((v['reference']-v['output'])**2*v['interval_s'] for v in rows if v['interval_s']>0 and v['time_s']>=.5-1e-12 and predicate(v['time_s'])) for k,predicate in (('before_pulse',lambda t:t<start-1e-12),('during_pulse',lambda t:start-1e-12<=t<stop-1e-12),('after_pulse',lambda t:t>=stop-1e-12))}
        energies.append(dict(case_id=r['case_id'],nrmse=r['metrics']['normalized_rmse'],error_energy=parts))
        axes[0].plot(t,[v['output'] for v in rows],c=COLORS[i],label=('Previous reference weight 0.5','Current accepted weight 1')[i]);axes[1].plot(t,[v['reference']-v['output'] for v in rows],c=COLORS[i]);axes[2].plot(t,[v['applied_input'] for v in rows],c=COLORS[i])
    for ax in axes:ax.axvspan(start,stop,color='#bc9154',alpha=.12)
    axes[0].axhline(.5,c='#aaa',ls='--');axes[0].legend();axes[0].set_ylabel('Output / m');axes[1].set_ylabel('Error / m');axes[2].set(xlabel='Time / s',ylabel='Applied input / N');fig.suptitle('Previously retained regression: '+after['case_id']);save(fig,'retained-regression')
    fig,ax=plt.subplots(figsize=(9,5),layout='constrained');x=np.arange(3)
    for i,e in enumerate(energies):
        bars=ax.bar(x+(i-.5)*.35,list(e['error_energy'].values()),.35,color=COLORS[i],label=('Previous weight 0.5','Current weight 1')[i]);ax.bar_label(bars,fmt='%.4f',padding=3)
    ax.set_xticks(x,['Before pulse','During pulse','After pulse']);ax.set(ylabel='Squared-error energy / m^2 s',title='Time-window diagnosis; not additive causal attribution');ax.legend();save(fig,'regression-windows')
    result=dict(outcome='no_replacement',proposed=49,new_structure_candidates=48,new_structure_schur_passed=0,
                newly_executed_closed_loop_runs=800,invalid_original_runs=400,auditable_recovered_runs=400,offline_saved_trace_replays=160,baseline_unchanged=True,new_validation_started=False,
                tests_passed=272,screen_points=176,closest_failure_id=cid,closest_failure_radius=closest['points'][-1]['spectral_radius'],
                velocity_diagnosis=velocity['cohorts'],regression=energies,figure_pairs=len(figures),figures=figures,
                source_note='2014 IFAC section 3 equation 20, prediction residual only; not SPC reproduction or inherited stability certificate')
    write(OUT/'summary.json',result)
    raw=''.join(f'<tr><td><a href="filtered_smith_dob/development-recovered/{r["trace_file"]}">{r["case_id"]}</a></td><td>{r["metrics"]["normalized_rmse"]:.5f}</td></tr>' for r in read(PHASE/'development-recovered/results.json'))
    images=''.join(f'<figure><a href="figures/{name}.svg"><img src="figures/{name}.png"></a></figure>' for name in figures)
    (OUT/'report.html').write_text(f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>滤波延迟预测结构：否定结果</title><style>body{{font:17px/1.8 "Microsoft YaHei",sans-serif;background:#11151b;color:#e0e7ed;max-width:1400px;margin:24px auto;padding:0 24px}}a{{color:#7ac9df}}img{{width:100%}}figure{{margin:28px 0}}td{{padding:5px;border-bottom:1px solid #46515a}}</style>
<h1>带滤波的延迟预测：未替换当前方案</h1><p>新增可选模型残差预测分支，272项测试通过；48组新候选均在1.8kg、0.3s角点存在非Schur模态。基线原400次因32对文件名重复而归档无效，保留原批次；改用唯一编号重跑400次并独立验收，合计执行800次。没有执行新候选的非线性性能排名或新种子验证。</p>
<p>160条旧轨迹离线复算不计入新闭环仿真。46项原超标中，直接观测速度的同滤波误差均高于现有位置差分，因此未用它替换微分反馈。线性模态图是完整内部模型计算，非新闭环仿真或全局稳定证明。</p>
<p><a href="summary.json">汇总</a> · <a href="protocol.md">原协议</a> · <a href="selection-recovery-audit.json">恢复后筛选审计</a> · <a href="data-incident.json">原批次归档错误</a> · <a href="counterexample-audit.json">独立反例审计</a> · <a href="failure-models.json">完整反例矩阵</a> · <a href="../../docs/FILTERED_PREDICTOR_RESULTS.md">结果与适用范围</a></p>{images}<h2>400条当前基线复核（重跑后唯一轨迹）</h2><table>{raw}</table></html>''',encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':main()
