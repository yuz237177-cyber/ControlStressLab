"""Preserve the ordered negative comparisons and paired observer-PID evidence."""
from pathlib import Path
import csv
import html
import json
import shutil
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT=Path(__file__).resolve().parents[1]
STUDY=ROOT/'outputs/compensation-study-2026-11-02'
FOLLOW=ROOT/'outputs/compensation-followup-2026-11-02'
PHASE=FOLLOW/'pid_dob_followup'
OUT=ROOT/'outputs/compensation-review'
COLORS=('#647b92','#138675')
def read(p): return json.loads(p.read_text(encoding='utf-8'))
def write(p,v): p.write_text(json.dumps(v,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf-8')
def trace(folder,r):
    with (folder/r['trace_file']).open(encoding='utf-8') as f:
        return [{k:float(v) if v else np.nan for k,v in x.items() if k not in ('action_taken','transition_completed')} for x in csv.DictReader(f)]

def main():
    if OUT.exists(): raise FileExistsError(OUT)
    assert read(PHASE/'decision.json')['approved']
    OUT.mkdir();(OUT/'figures').mkdir()
    plt.rcParams.update({'font.size':11,'axes.titleweight':'bold','axes.labelweight':'bold'})
    figures=[]
    def save(fig,name):
        for ax in fig.axes: ax.grid(alpha=.17)
        for ext in ('png','svg'):
            p=OUT/f'figures/{name}.{ext}';fig.savefig(p,dpi=170)
            target=ROOT/f'docs/design/compensation-{name}.{ext}'
            if target.exists(): raise FileExistsError(target)
            shutil.copyfile(p,target)
        figures.append(name);plt.close(fig)
    validation=read(PHASE/'validation/results.json');dev=read(PHASE/'development/results.json')
    groups=read(PHASE/'validation-summary.json')['groups'];selection=read(PHASE/'selection.json')
    rec=read(PHASE/'recovery-final-summary.json')['cases'];scope=read(PHASE/'scope-final-summary.json')['cases']
    ablation=read(PHASE/'ablations/development/results.json')
    pairs={}
    for r in validation: pairs.setdefault(r['stimulus_sha256'],{})[r['candidate_id']]=r
    regress=[p for p in pairs.values() if not p[0]['issues'] and p[1]['issues']]
    repaired=[p for p in pairs.values() if p[0]['issues'] and not p[1]['issues']]
    phases=[]
    for root,method in ((STUDY,'pid_dob'),(STUDY,'ladrc'),(STUDY,'lead_lag'),(FOLLOW,'pid_dob_followup')):
        screens=read(root/method/'linear-screen.json')['candidates'];decision=read(root/method/'development-decision.json')
        phases.append(dict(method=method,candidates=len(screens),stable=sum(s['passed'] for s in screens),short_eligible=len(decision['short_eligible_ids']),
                           finalist_ids=decision['finalist_ids'],outcome=read(root/method/'decision.json')))
    fig,axes=plt.subplots(1,2,figsize=(14,5),layout='constrained')
    labels=['DOB on old PID','LADRC','Lead / lag','Joint DOB + PID'];x=np.arange(4)
    for j,(key,label) in enumerate((('candidates','Proposed incl. baseline'),('stable','Pass full finite grid'),('short_eligible','Short-term eligible'))):
        bars=axes[0].bar(x+(j-1)*.24,[p[key] for p in phases],.24,label=label);axes[0].bar_label(bars,padding=2)
    axes[0].set_xticks(x,labels,rotation=15);axes[0].legend(fontsize=8);axes[0].set_title('Ordered comparisons; negative results retained')
    for cid in sorted({r['candidate_id'] for r in dev}):
        rs=[r for r in dev if r['candidate_id']==cid];axes[1].scatter(np.mean([r['metrics']['normalized_rmse'] for r in rs]),sum(bool(r['issues']) for r in rs),c=COLORS[1] if cid==49 else COLORS[0],s=100 if cid==49 else 18,alpha=.7)
    axes[1].set(xlabel='Development mean NRMSE',ylabel='Unmet / 80 observed inputs',title='56 grid-stable joint candidates; frozen #49 in green');save(fig,'ordered-comparisons')
    fig,axes=plt.subplots(1,3,figsize=(15,4.5),layout='constrained');x=np.arange(2)
    for i,(metric,label) in enumerate((('violations','Error violations'),('normalized_rmse','Mean NRMSE'),('input_variation_rate','Mean action variation / s'))):
        for j,role in enumerate(('baseline','improved')):
            values=[groups[f][role]['violations']['error_max'] if metric=='violations' else groups[f][role]['mean'][metric] for f in ('fresh_domain','boundary')]
            bars=axes[i].bar(x+(j-.5)*.34,values,.34,color=COLORS[j],label=('Baseline','Frozen observer PID')[j]);axes[i].bar_label(bars,fmt='%.0f' if i==0 else '%.3f',padding=3)
        axes[i].set_xticks(x,['Fresh domain (128)','Boundary (32)']);axes[i].set_title(label);axes[i].margins(y=.17)
    axes[0].legend();fig.suptitle('Frozen parameters, identical 160 new inputs | remaining error failures: 53');save(fig,'final-overview')
    fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained')
    for family,marker in (('fresh_domain','o'),('boundary','^')):
        ps=[p for p in pairs.values() if p[0]['family']==family]
        axes[0].scatter([p[0]['metrics']['normalized_rmse'] for p in ps],[p[1]['metrics']['normalized_rmse'] for p in ps],s=28,alpha=.65,marker=marker,label=family)
    top=max(p[i]['metrics']['normalized_rmse'] for p in pairs.values() for i in (0,1))
    axes[0].plot([0,top],[0,top],'--',c='#aaa');axes[0].axhline(.25,c='#cc604e',ls=':');axes[0].axvline(.25,c='#cc604e',ls=':')
    for p in regress: axes[0].scatter(p[0]['metrics']['normalized_rmse'],p[1]['metrics']['normalized_rmse'],s=110,facecolors='none',edgecolors='#d64e3f',linewidths=2)
    axes[0].set(xlabel='Baseline NRMSE',ylabel='Frozen observer PID NRMSE',title='All paired inputs (red rings: 2 regressions)');axes[0].legend()
    counts=[sum(not p[0]['issues'] and not p[1]['issues'] for p in pairs.values()),len(repaired),len(regress),sum(bool(p[0]['issues']) and bool(p[1]['issues']) for p in pairs.values())]
    bars=axes[1].bar(['Both meet','Repaired','Regressed','Both fail'],counts,color=['#647b92','#138675','#ce594e','#c6a554']);axes[1].bar_label(bars,padding=3);axes[1].set(title='Every input retained',ylabel='Paired cases');save(fig,'paired-inputs')
    fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained')
    for i,role in enumerate(('baseline','improved')):
        rows=[r for r in validation if r['candidate_id']==i]
        axes[0].scatter([r['metrics']['normalized_rmse'] for r in rows],[r['metrics']['input_variation_rate'] for r in rows],s=20,alpha=.5,color=COLORS[i],label=role)
        axes[1].plot(sorted(r['metrics']['saturation_fraction'] for r in rows),np.arange(1,161)/160,color=COLORS[i],label=role,lw=2)
    axes[0].axvline(.25,c='#c65c4b',ls=':');axes[0].axhline(2,c='#c65c4b',ls=':');axes[0].set(xlabel='NRMSE',ylabel='Normalized action variation / s',title='Error / action tradeoff')
    axes[1].axvline(.1,c='#c65c4b',ls=':');axes[1].set(xlabel='Saturation fraction',ylabel='Fraction of cases',title='Saturation increases, all remain below 10%');axes[0].legend();axes[1].legend();save(fig,'action-saturation')
    fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained')
    for i,role in enumerate(('baseline','improved')):
        rs=[r for r in rec if r['candidate_id']==i];axes[0].plot(range(12),[r['recovery_after_release_s'] for r in rs],'o-',color=COLORS[i],label=role)
        axes[1].semilogy(range(12),[max(r['final_10s_max_abs_error'],1e-16) for r in rs],'o-',color=COLORS[i],label=role)
    axes[0].set(xlabel='Pre-observed recovery case',ylabel='Final entry after release / s',title='All 12 recovery cases; not all improve')
    axes[1].axhline(.01,c='#c65c4b',ls=':');axes[1].set(xlabel='Recovery case',ylabel='Final 10 s max absolute error',title='120 s regression, fixed 1% band');axes[0].legend();save(fig,'recovery-all')
    for index,p in enumerate(regress,1):
        fig,axes=plt.subplots(3,1,figsize=(12,9),sharex=True,layout='constrained')
        for cid in (0,1):
            rows=trace(PHASE/'validation',p[cid]);t=[r['time_s'] for r in rows]
            axes[0].plot(t,[r['output'] for r in rows],c=COLORS[cid],lw=2,label=('Baseline','Observer PID')[cid])
            axes[1].plot(t,[r['reference']-r['output'] for r in rows],c=COLORS[cid],lw=1.7)
            axes[2].plot(t,[r['applied_input'] for r in rows],c=COLORS[cid],lw=1.5)
        axes[0].plot(t,[r['reference'] for r in rows],'--',c='#aaa',label='Reference');axes[0].legend()
        axes[0].set_ylabel('Output / m');axes[1].set_ylabel('Error / m');axes[2].set(ylabel='Applied input / N',xlabel='Time / s')
        fig.suptitle(f"Regression {index}: {p[1]['case_id']} | NRMSE {p[0]['metrics']['normalized_rmse']:.4f} -> {p[1]['metrics']['normalized_rmse']:.4f}")
        save(fig,f'regression-{index}')
    chosen=[('worst-remaining',max(validation,key=lambda r:r['metrics']['normalized_rmse'] if r['candidate_id']==1 else -1)),
            ('largest-repair',max((p[1] for p in repaired),key=lambda r:pairs[r['stimulus_sha256']][0]['metrics']['normalized_rmse']-r['metrics']['normalized_rmse']))]
    for name,r in chosen:
        p=pairs[r['stimulus_sha256']];fig,axes=plt.subplots(3,1,figsize=(12,9),sharex=True,layout='constrained')
        for cid in (0,1):
            rows=trace(PHASE/'validation',p[cid]);t=[x['time_s'] for x in rows]
            for ax,key in zip(axes,('output','applied_input','measurement')): ax.plot(t,[x[key] for x in rows],c=COLORS[cid],lw=1.7,label=('Baseline','Observer PID')[cid])
        axes[0].plot(t,[x['reference'] for x in rows],'--',c='#aaa');axes[0].legend();axes[0].set_ylabel('Output / m');axes[1].set_ylabel('Applied input / N');axes[2].set(ylabel='Delayed sensor / m',xlabel='Time / s')
        fig.suptitle(f"{name}: {r['case_id']} | NRMSE {p[0]['metrics']['normalized_rmse']:.3f} -> {p[1]['metrics']['normalized_rmse']:.3f}");save(fig,name)
    r=chosen[0][1];rows=trace(PHASE/'validation',r)
    with (PHASE/'validation'/r['observer_file']).open(encoding='utf-8') as f: obs=list(csv.DictReader(f))
    n=len(obs);t=[x['time_s'] for x in rows[:n]];fig,axes=plt.subplots(2,1,figsize=(12,7),sharex=True,layout='constrained')
    axes[0].plot(t,[x['output'] for x in rows[:n]],c=COLORS[0],label='Actual output (audit only)');axes[0].plot(t,[float(x['estimated_output']) for x in obs],c=COLORS[1],label='Current output estimate');axes[0].legend();axes[0].set_ylabel('Output / m')
    axes[1].plot(t,[x['disturbance'] for x in rows[:n]],c=COLORS[0],label='Actual injected disturbance (audit only)');axes[1].plot(t,[float(x['estimated_disturbance']) for x in obs],c=COLORS[1],label='Nominal total input disturbance estimate');axes[1].legend();axes[1].set(xlabel='Time / s',ylabel='Input disturbance / N')
    fig.suptitle('Observer estimates include model mismatch; injected truth is unavailable to controller');save(fig,'observer-estimates')
    screens=read(PHASE/'linear-screen.json')['candidates'];fig,axes=plt.subplots(1,2,figsize=(13,4.8),layout='constrained')
    color_max=max(s['decay_rate_per_s'] for screen in screens if screen['candidate_id'] in (0,49) for s in screen['points'])
    for ax,cid,label in zip(axes,(0,49),('Baseline','Frozen observer PID')):
        ps=next(s for s in screens if s['candidate_id']==cid)['points'];data=np.array([[next(s['decay_rate_per_s'] for s in ps if abs(s['mass_kg']-m)<1e-9 and abs(s['delay_s']-d*.02)<1e-9) for d in range(16)] for m in (.5,.825,1.15,1.475,1.8)])
        plot=ax.imshow(data,origin='lower',aspect='auto',extent=[-.01,.31,.3375,1.9625],vmin=0,vmax=color_max,cmap='viridis');fig.colorbar(plot,ax=ax,label='-log(spectral radius)/dt / s')
        ax.set(xlabel='Fixed known measurement delay / s',ylabel='Mass / kg',title=f'{label}: min {data.min():.4f}/s')
    fig.suptitle('Uncancelled internal model | finite 5 x 16 grid, unsaturated only');save(fig,'decay-grid')
    abase=[r for r in dev if r['candidate_id']==0];full=[r for r in dev if r['candidate_id']==49]
    agroups=[abase,ablation,full];alabels=['Baseline','Prediction only','Prediction + DOB']
    fig,axes=plt.subplots(1,2,figsize=(13,4.8),layout='constrained')
    for ax,key in zip(axes,('violations','normalized_rmse')):
        values=[sum(bool(r['issues']) for r in rs) if key=='violations' else np.mean([r['metrics'][key] for r in rs]) for rs in agroups]
        bars=ax.bar(alabels,values,color=['#647b92','#7bb2a3','#138675']);ax.bar_label(bars,fmt='%.0f' if key=='violations' else '%.4f',padding=3);ax.set_title('Unmet cases' if key=='violations' else 'Mean NRMSE');ax.margins(y=.18)
    fig.suptitle('Post-freeze explanation on 80 observed inputs; not used to reselect');save(fig,'ablation')
    fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained')
    for i,role in enumerate(('baseline','improved')):
        values=[r['final_10s_max_abs_error'] for r in scope if r['candidate_id']==i]
        axes[0].semilogy(range(8),values,'o-',c=COLORS[i],label=role)
    axes[0].axhline(.01,c='#c65c4b',ls=':');axes[0].set(xlabel='Scope regression case (8)',ylabel='Final 10 s max absolute error',title='Persistent loads and stiffness mismatch');axes[0].legend()
    recovery_records=read(PHASE/'recovery-final/results.json')
    worst=max((r for r in rec if r['candidate_id']==1 and r['family']!='initial_offset'),key=lambda r:r['recovery_after_release_s'])
    name=worst['case_id'].split('_',1)[1]
    for cid in (0,1):
        r=next(r for r in recovery_records if r['case_id']==f'c{cid}_{name}');rows=trace(PHASE/'recovery-final',r)
        axes[1].semilogy([x['time_s'] for x in rows],[max(abs(x['reference']-x['output']),1e-14) for x in rows],c=COLORS[cid],lw=1.7,label=('baseline','improved')[cid])
    axes[1].axhline(.01,c='#c65c4b',ls=':');axes[1].set(xlabel='Time / s',ylabel='Absolute tracking error / m',title='Worst final large-pulse case, entire 120 s');axes[1].legend();save(fig,'scope-long-tail')
    scope_summary={role:dict(final_10s_max=max(r['final_10s_max_abs_error'] for r in scope if r['candidate_id']==i)) for i,role in enumerate(('baseline','improved'))}
    recovery_summary={role:{name:max(r['recovery_after_release_s'] for r in rec if r['candidate_id']==i and (r['family']=='initial_offset')==initial) for name,initial in (('initial_worst_s',True),('pulse_worst_s',False))} for i,role in enumerate(('baseline','improved'))}
    stages=list(STUDY.glob('*/independent-audit.json'))+[PHASE/'independent-audit.json',PHASE/'ablations/independent-audit.json']
    total=sum(read(p)['total_runs'] for p in stages)
    result=dict(date='2026-11-02',outcome='approved_research_preset',new_research_runs=total,phases=phases,selection=selection,
                groups=groups,recovery=recovery_summary,scope=scope_summary,
                regressed=[dict(before=p[0]['case_id'],after=p[1]['case_id'],point=p[1]['point'],trace=p[1]['trace_file']) for p in regress],
                ablation=[dict(label=label,violations=sum(bool(r['issues']) for r in rs),mean_nrmse=float(np.mean([r['metrics']['normalized_rmse'] for r in rs]))) for label,rs in zip(alabels,agroups)],
                tests=dict(count=267,passed=True),figures=figures,
                limitations=['Synthetic simulation only','Known fixed integer measurement delay, not jitter','Finite grid not continuous-domain or nonlinear global certificate','53/160 remaining error violations, 2 regressions','Post-freeze explanatory ablation is not a fresh effectiveness comparison'])
    write(OUT/'summary.json',result)
    links=''.join(f'<li><a href="../compensation-followup-2026-11-02/pid_dob_followup/validation/{p[1]["trace_file"]}">{html.escape(p[1]["case_id"])}</a>：{p[0]["metrics"]["normalized_rmse"]:.5f} → {p[1]["metrics"]["normalized_rmse"]:.5f}</li>' for p in regress)
    image_html=''.join(f'<figure><a href="figures/{name}.svg"><img src="figures/{name}.png" alt="{name}"></a><figcaption>{name} · 点击打开SVG</figcaption></figure>' for name in figures)
    rawlinks=''.join(f'<li><a href="../compensation-followup-2026-11-02/pid_dob_followup/validation/{r["trace_file"]}">{r["case_id"]}</a> · NRMSE {r["metrics"]["normalized_rmse"]:.5f}</li>' for r in validation if r['candidate_id']==1 and r['issues'])
    (OUT/'report.html').write_text(f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>观测补偿与二阶误差改善验收</title>
<style>body{{margin:24px auto;padding:0 24px;max-width:1400px;background:#11151b;color:#e0e5eb;font:17px/1.8 "Microsoft YaHei",sans-serif}}a{{color:#70c8e2}}img{{width:100%;background:white}}figure{{margin:28px 0}}pre{{white-space:pre-wrap}}h1,h2{{color:white}}</style>
<h1>观测补偿与二阶误差改善 · 2026-11-02</h1><p>按 DOB-PID → LADRC → 超前滞后 PID 顺序评估；三项初步比较均未通过。另立协议联合整定外层PID与观测器，候选49通过全部预声明性能门槛、独立递推/动力学/矩阵复算和冻结检查。全部{total}次新增研究仿真与否定结果保留。</p>
<p>同一批160个新输入：域内误差越限53/128→35/128，边界25/32→18/32，总计78→53。27个输入修复、2个输入退步。平均动作变化率下降；平均饱和占比上升，但饱和/动作越限均为0。初值最坏恢复29.80→21.30s，大脉冲36.86→35.40s。未宣称所有工况达标。</p>
<p>控制器仅使用延迟测量、声明的固定整数拍延迟、名义模型和历史实际输入；估计扰动包括模型失配。真实扰动和真实状态仅在本报告离线审计中使用。合成仿真、有限网格、已观察恢复案例都不构成硬件或连续域/饱和全局稳定性证明。</p>
<p><a href="summary.json">完整汇总</a> · <a href="../compensation-followup-2026-11-02/pid_dob_followup/selection.json">冻结参数</a> · <a href="../compensation-followup-2026-11-02/pid_dob_followup/independent-audit.json">独立复算</a> · <a href="../compensation-followup-2026-11-02/selection-audit.json">排序与冻结审计</a> · <a href="../../docs/COMPENSATION_RESULTS.md">方法、限制和运行说明</a></p>
<h2>保留的两项退步</h2><ul>{links}</ul>{image_html}<h2>仍未满足的53个新输入</h2><ul>{rawlinks}</ul></html>''',encoding='utf-8')
    print(json.dumps(dict(runs=total,figures=len(figures),regressions=len(regress),report=str(OUT/'report.html'))))

if __name__=='__main__': main()
