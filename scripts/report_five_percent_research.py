"""Immutable review of strict-goal research and separately labelled diagnostics."""
import csv,html,json,shutil
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'outputs/five-percent-research-2026-11-03'
NAMES=('preview-mpc-pilot','preview-mpc-solver','preview-pulse-pilot','preview-pulse-action','preview-reserve-pilot','preview-end-scenario')
LABELS=('Preview MPC','Converged QP','Pulse history fit','Faster action','Reserve target','End scenarios')
COLORS=('#647b92','#188675','#c0774d','#9b78b3')
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def trace(root,r):
    name=r.get('trace_file',r.get('label','')+'/trace.csv')
    with (root/name).open(encoding='utf-8') as f:return [{k:float(v) if v else np.nan for k,v in row.items() if k not in ('action_taken','transition_completed')} for row in csv.DictReader(f)]
def main():
    if OUT.exists():raise FileExistsError(OUT)
    phases=[]
    for name,label in zip(NAMES,LABELS):
        root=ROOT/f'outputs/{name}-2026-11-03';assert read(root/'independent-raw-audit.json')['passed'];records=read(root/'results.json');summary=read(root/'summary.json')
        if name=='preview-mpc-pilot':
            rs=[r for r in records if r['method']=='preview_mpc'];best=dict(candidate_id=0,passes=0,worst_nrmse=max(r['nrmse'] for r in rs))
        else:
            best=min(summary['candidates'],key=lambda c:(-c['passes'],c['worst_nrmse'],c['candidate_id']));rs=[r for r in records if r['candidate_id']==best['candidate_id']]
        phases.append(dict(name=name,label=label,root=root,records=records,summary=summary,best=best,selected_records=rs))
    caproot=ROOT/'outputs/preview-capability-diagnosis-2026-11-03';assert read(caproot/'independent-raw-audit.json')['passed'];cap=read(caproot/'summary.json');caprecords=read(caproot/'results.json')
    assert read(ROOT/'outputs/preview-planning-audit-2026-11-03/receipt.json')['passed']
    OUT.mkdir();(OUT/'figures').mkdir();figures=[];plt.rcParams.update({'font.size':11,'axes.titleweight':'bold','axes.labelweight':'bold'})
    def save(fig,name):
        for ax in fig.axes:ax.grid(alpha=.15)
        for ext in ('png','svg'):
            p=OUT/f'figures/{name}.{ext}';fig.savefig(p,dpi=170);target=ROOT/f'docs/design/five-percent-research-{name}.{ext}'
            if target.exists():raise FileExistsError(target)
            shutil.copyfile(p,target)
        figures.append(name);plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(14,5),layout='constrained');x=np.arange(len(phases))
    bars=axes[0].bar(x,[100*p['best']['worst_nrmse'] for p in phases],color=COLORS[0]);axes[0].bar_label(bars,fmt='%.2f%%',padding=3);axes[0].axhline(5,c=COLORS[2],ls='--');axes[0].set_title('Worst NRMSE of each development observation');axes[0].set_ylabel('NRMSE / %')
    bars=axes[1].bar(x,[p['best']['passes'] for p in phases],color=COLORS[1]);axes[1].bar_label(bars,padding=3);axes[1].set(ylim=(0,9),ylabel='Cases passing error/action/clipping / 8',title='No phase passed all 8 original 0.2 s / 5 N cases')
    for ax in axes:ax.set_xticks(x,[p['label'] for p in phases],rotation=20,ha='right')
    save(fig,'development-phases')
    observed=min(phases,key=lambda p:p['best']['worst_nrmse']);rs=observed['selected_records'];baseline=[r for r in phases[0]['records'] if r['method']=='baseline'];selected={r['case_index']:r for r in rs};base={int(r['label'].split('-')[-1]):r for r in baseline}
    fig,ax=plt.subplots(figsize=(12,5),layout='constrained');x=np.arange(8)
    for i,p in enumerate((phases[0],phases[2],phases[3],phases[4])):
        ordered=sorted(p['selected_records'],key=lambda r:r.get('case_index',int(r.get('label','x-00').split('-')[-1])));ax.bar(x+(i-1.5)*.2,[100*r['nrmse'] for r in ordered],.2,label=p['label'],color=COLORS[i])
    ax.axhline(5,c='#bd4c40',ls='--');ax.set_xticks(x,[f'Case {i}' for i in range(8)]);ax.set(ylabel='NRMSE / %',title='Identical 8 observed inputs; all regressions retained');ax.legend(fontsize=9);save(fig,'paired-boundaries')
    fig,ax=plt.subplots(figsize=(10,6),layout='constrained')
    for j,p in enumerate(phases[1:]):
        for c in p['summary']['candidates']:
            rows=[r for r in p['records'] if r['candidate_id']==c['candidate_id']];variation=max(r['input_variation_rate'] for r in rows);ax.scatter(100*c['worst_nrmse'],variation,c=COLORS[j%4],alpha=.6,s=35,label=p['label'] if c['candidate_id']==0 else None)
    ax.axvline(5,c='#bd4c40',ls='--');ax.axhline(2,c='#bd4c40',ls='--');ax.set(xlabel='Worst development NRMSE / %',ylabel='Worst action variation / s',title='Error and control action constraints must both pass');ax.legend(fontsize=9);save(fig,'error-action')
    def overlay(index,name):
        r=selected[index];before=base[index];fig,axes=plt.subplots(3,1,figsize=(12,9),sharex=True,layout='constrained')
        for j,(root,item) in enumerate(((phases[0]['root'],before),(observed['root'],r))):
            rows=trace(root,item);t=[v['time_s'] for v in rows];axes[0].plot(t,[v['output'] for v in rows],c=COLORS[j],lw=1.8,label=('Prior PID preset','Development observation')[j]);axes[1].plot(t,[v['reference']-v['output'] for v in rows],c=COLORS[j]);axes[2].plot(t,[v['applied_input'] for v in rows],c=COLORS[j])
        axes[0].plot(t,[v['reference'] for v in rows],'--',c='#999');axes[0].legend();axes[0].set_ylabel('Output / m');axes[1].set_ylabel('Error / m');axes[2].set(xlabel='Time / s',ylabel='Applied input / N');fig.suptitle('Observed boundary '+str(index)+' | not a frozen or accepted controller');save(fig,name)
    overlay(1,'negative-long');overlay(2,'positive-short')
    r=selected[2];folder=observed['root']/Path(r['trace_file']).parent;raw=trace(observed['root'],r)
    with (folder/'observer.csv').open(encoding='utf-8') as f:obs=list(csv.DictReader(f))
    fig,axes=plt.subplots(2,1,figsize=(12,7),sharex=True,layout='constrained');t=[v['time_s'] for v in raw[:-1]]
    axes[0].plot(t,[v['disturbance'] for v in raw[:-1]],c=COLORS[0],label='True injected pulse (offline only)');axes[0].plot(t,[float(v['estimated_disturbance']) for v in obs],c=COLORS[1],label='Estimate from arrived measurements');axes[1].plot(t,[v['applied_input'] for v in raw[:-1]],c=COLORS[1]);
    for ax in axes:
        for time in (1.42,2.02):ax.axvline(time,c=COLORS[2],ls='--',alpha=.6)
        ax.set_xlim(1.1,2.6)
    axes[0].legend(fontsize=9);axes[0].set(ylabel='Force / N',title='Unknown onset/end, sensor delay 0.2 s; first affected samples marked');axes[1].set(xlabel='Time / s',ylabel='Actual input / N');save(fig,'estimate-information-delay')
    fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained')
    for j,index in enumerate((0,2)):
        r=selected[index];rows=trace(observed['root'],r);width=r['config']['disturbance']['pulse_width_s'];stop=1.2+width
        vals=[sum((v['reference']-v['output'])**2*v['interval_s'] for v in rows if v['interval_s']>0 and v['time_s']>=.5-1e-12 and (lo-1e-12<=v['time_s']<hi-1e-12)) for lo,hi in ((.5,1.2),(1.2,stop),(stop,12.))]
        bars=axes[j].bar(['Startup','Pulse','After pulse'],vals,color=COLORS[:3]);axes[j].bar_label(bars,fmt='%.4f',padding=3);axes[j].set(ylabel='Squared-error energy / m²s',title=f'Case {index}; descriptive windows, not causal decomposition');axes[j].margins(y=.15)
    save(fig,'error-windows')
    capbest=[]
    for limit,delay in ((5.,.1),(8.,.2),(12.,.2)):
        c=min([r for r in cap['candidates'] if r['parameters']['limit']==limit and r['parameters']['delay']==delay],key=lambda r:(-r['passes'],r['worst_nrmse'],r['candidate_id']));capbest.append(c)
    current=observed['best'];labels=['Current 5N / .20s','Diagnostic 5N / .10s','Diagnostic 8N / .20s','Diagnostic 12N / .20s']
    fig,axes=plt.subplots(1,2,figsize=(14,5),layout='constrained');allc=[current]+capbest
    bars=axes[0].bar(range(4),[100*c['worst_nrmse'] for c in allc],color=[COLORS[0],COLORS[1],COLORS[2],COLORS[3]]);axes[0].bar_label(bars,fmt='%.2f%%',padding=3);axes[0].axhline(5,c='#bd4c40',ls='--');axes[0].set(ylabel='Worst NRMSE / %',title='Different physical tasks: development diagnostics only')
    bars=axes[1].bar(range(4),[c['passes'] for c in allc],color=COLORS);axes[1].bar_label(bars,padding=3);axes[1].set(ylim=(0,9),ylabel='Passing observed inputs / 8',title='Counterfactual passes do not satisfy the current task')
    for ax in axes:ax.set_xticks(range(4),labels,rotation=15,ha='right')
    save(fig,'capability-diagnostics')
    fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained')
    for j,c in enumerate(capbest):
        rows=[r for r in caprecords if r['candidate_id']==c['candidate_id']];axes[0].bar(j,max(r['metrics']['input_total_variation_V'] for r in rows),color=COLORS[j]);axes[1].bar(j,max(r['input_variation_rate'] for r in rows),color=COLORS[j])
    axes[0].set(ylabel='Worst total input variation / N',title='Actual action amount');axes[1].axhline(2,c='#bd4c40',ls='--');axes[1].set(ylabel='Worst normalized variation / s',title='Normalization uses each actuator capacity')
    for ax in axes:ax.set_xticks(range(3),labels[1:],rotation=15,ha='right')
    save(fig,'capability-actions')
    fig,axes=plt.subplots(2,1,figsize=(13,7),sharex=True,layout='constrained')
    for j,mass in enumerate((.5,1.8)):
        root=ROOT/f'outputs/preview-reserve-policy-2026-11-03/mass-{mass}';v=read(root/'reference-target.json')['values'];u=np.load(root/'solution.npz')['x'][:600];axes[0].plot(np.arange(601)*.02,v,c=COLORS[j],label=f'Nominal design mass {mass} kg');axes[1].plot(np.arange(600)*.02,u,c=COLORS[j])
    axes[0].plot([0,.5,.5,12],[0,0,.5,.5],'--',c='#888');axes[0].legend();axes[0].set(ylabel='Internal nominal output / m',title='Offline reserve design; not deployed closed-loop performance');axes[1].set(xlabel='Time / s',ylabel='Shared nominal input / N');save(fig,'nominal-reserve-plan')
    audit=read(ROOT/'outputs/preview-planning-audit-2026-11-03/receipt.json');done=[r for r in audit['lp_results'] if r['verified']];fig,ax=plt.subplots(figsize=(11,5),layout='constrained');x=np.arange(len(done))
    for j,(key,label) in enumerate((('lower_nrmse','Necessary lower bound'),('relaxed_solution_true_worst_nrmse','Optimistic relaxed feasible value'))):
        bars=ax.bar(x+(j-.5)*.34,[100*r[key] for r in done],.34,color=COLORS[j],label=label);ax.bar_label(bars,fmt='%.2f%%',padding=3)
    ax.axhline(5,c=COLORS[2],ls='--');ax.set_xticks(x,[Path(r['folder']).name for r in done]);ax.set(ylabel='NRMSE / %',title='Relaxations below 5% do not prove an implementable controller');ax.legend(fontsize=9);save(fig,'planning-relaxations')
    legacy=read(ROOT/'outputs/five-percent-feasibility-2026-11-03/summary.json');fig,ax=plt.subplots(figsize=(11,5),layout='constrained');ax.plot(np.arange(1,161),sorted(100*r['nrmse'] for r in legacy['current_saved_cases']),lw=2,c=COLORS[0]);ax.axhline(5,c=COLORS[2],ls='--',label='New 5% requirement');ax.axhline(25,c='#999',ls=':',label='Legacy 25% threshold');ax.set(xlabel='Old saved input ordered by NRMSE',ylabel='NRMSE / %',title='Historical .30 s task re-scored; not the new .20 s pilot');ax.legend();save(fig,'legacy-threshold-rescore')
    metadata=[dict(name=p['name'],label=p['label'],runs=len(p['records']),best=p['best']) for p in phases]
    summary=dict(scope='5N / 0.20s current task not achieved; counterfactual capability tests separate; all data is development',
        approved_current_task=dict(input_limit=5.,maximum_delay=.2,target=.05,reference_preview=True,unknown_disturbance=True),
        current_task_passed=False,new_validation_started=False,source_integrated=False,primary_formal_runs=sum(len(p['records']) for p in phases),
        smoke_executions=2,smoke_raw_available=1,counterfactual_runs=48,total_research_executions=2+48+sum(len(p['records']) for p in phases),
        saved_full_trajectories=1+48+sum(len(p['records']) for p in phases),phases=metadata,observed_best=dict(phase=observed['name'],candidate=observed['best']),capability_diagnostics=capbest,
        figure_pairs=len(figures),figures=figures,planning_unconverged=1,full_product_tests_rerun=False,product_source_changed=False)
    (OUT/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    raw=''
    for root,label in [(p['root'],p['label']) for p in phases]+[(caproot,'Counterfactual capability')]:
        for folder in sorted(p for p in root.iterdir() if p.is_dir() and (p/'result.json').exists()):
            r=read(folder/'result.json');href='../'+(folder/'trace.csv').relative_to(ROOT/'outputs').as_posix();raw+=f'<tr><td>{label}</td><td><a href="{href}">{folder.name}</a></td><td>{100*r["nrmse"]:.3f}%</td></tr>'
    images=''.join(f'<figure><a href="figures/{n}.svg"><img src="figures/{n}.png" alt="{n}"></a></figure>' for n in figures)
    (OUT/'report.html').write_text(f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>5%目标研发：原域未达到</title><style>body{{font:17px/1.8 "Microsoft YaHei",sans-serif;background:#11151b;color:#e0e7ee;max-width:1400px;margin:24px auto;padding:0 24px}}a{{color:#7ac9df}}img{{width:100%}}figure{{margin:28px 0}}td{{padding:5px;border-bottom:1px solid #46515a}}</style>
<h1>逐工况5%：5N／0.20s研究尚未通过</h1><p>六轮开发及能力诊断合计{summary['total_research_executions']}次研究执行，保存{summary['saved_full_trajectories']}条完整轨迹；初次连通仅有汇总，随后已确定性复现并导出。未进行新冻结验证或产品整合，旧稳定预设保留。</p><p>0.10s／5N和0.20s／12N的8项开发通过属于不同物理任务，不能替代当前0.20s／5N目标。它们尚未经过新输入或全域验收。乐观规划下界低于5%不等于已实现控制器通过。</p>
<p><a href="summary.json">精确汇总</a> · <a href="../../docs/FIVE_PERCENT_RESEARCH_RESULTS.md">方法、限制与全部依据</a> · <a href="../../docs/FIVE_PERCENT_TARGET.json">已确认目标</a></p>{images}<h2>全部完整轨迹（原始数据、未筛掉失败）</h2><table>{raw}</table></html>''',encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__':main()
