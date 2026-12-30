"""Retain every development/fresh/long trajectory and create reviewable PNG/SVG reports."""
import csv,html,json,math,shutil
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from preview_evidence_catalog import software_ledger,active_round
ROOT=Path(__file__).resolve().parents[1];BASE=ROOT/'outputs/preview-tenth-second-2026-11-03';OUT=BASE/'report'
COLORS=('#647b92','#188675','#c0774d','#9b78b3')
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def raw(r):
    with (BASE/r['trace_file']).open(encoding='utf-8') as f:
        return {k:np.array([float(x[k]) if x[k] else np.nan for x in rows]) for rows in [list(csv.DictReader(f))] for k in rows[0] if k not in ('action_taken','transition_completed')}
def config(r):return read((BASE/r['trace_file']).parent/'config.json')
def main():
    if OUT.exists():raise FileExistsError(OUT)
    phases=('development','refinement/full','weighted/full','guarded/full','mass-scheduled/full','reserve-cost/full')
    labels=('初始参数','固定平滑','累计证据','当前负载门控','估计质量协调','输入余量协调')
    summaries=[read(BASE/p/'summary.json') for p in phases]
    round_number,suffix=active_round();software=software_ledger()
    selected=read(BASE/f'frozen{suffix}/selection.json');validation=read(BASE/f'validation{suffix}/summary.json');long=read(BASE/f'long{suffix}/summary.json')
    assert selected['chosen']['passes']==selected['chosen']['cases'] and validation['preview_passes']==172 and long['recovery_passes']==12,'Strict goal is pending: use the explicit pending-goal checkpoint report.'
    allsets=[];audits=[]
    for p in sorted(BASE.rglob('results.json')):
        if p.parent==OUT or not (p.parent/'summary.json').exists():continue
        audit=read(p.parent/'independent-raw-audit.json');assert audit['passed']
        allsets.append((p.parent.relative_to(BASE).as_posix(),read(p)));audits.append(audit)
    rs=read(BASE/f'validation{suffix}/results.json');preview={r['case_index']:r for r in rs if r['method']=='preview'};baseline={r['case_index']:r for r in rs if r['method']=='baseline'}
    ids=sorted(preview);assert ids==sorted(baseline) and len(ids)==172
    OUT.mkdir();(OUT/'figures').mkdir();figures=[]
    font=Path('C:/Windows/Fonts/msyh.ttc')
    if font.exists():plt.rcParams['font.family']=FontProperties(fname=str(font)).get_name()
    plt.rcParams.update({'font.size':11,'axes.titleweight':'bold','axes.labelweight':'bold','axes.unicode_minus':False})
    def save(fig,name):
        for ax in fig.axes:ax.grid(alpha=.15)
        for ext in ('png','svg'):
            p=OUT/f'figures/{name}.{ext}';fig.savefig(p,dpi=170)
            target=ROOT/f'docs/design/preview-010-{name}.{ext}'
            if target.exists():raise FileExistsError(target)
            shutil.copyfile(p,target)
        figures.append(name);plt.close(fig)
    best=[min(s['candidates'],key=lambda c:(-c['passes'],c['worst_nrmse'],c['worst_variation'],c['candidate_id'])) for s in summaries]
    fig,axes=plt.subplots(1,2,figsize=(14,5),layout='constrained');x=np.arange(len(best))
    for ax,key,color in ((axes[0],'worst_nrmse',COLORS[0]),(axes[1],'passes',COLORS[1])):
        values=[c[key]*(100 if key=='worst_nrmse' else 1) for c in best];bars=ax.bar(x,values,color=color);ax.bar_label(bars,fmt='%.2f' if key=='worst_nrmse' else '%d',padding=4);ax.set_xticks(x,labels,rotation=15)
    axes[0].axhline(5,c=COLORS[2],ls='--');axes[0].set(ylabel='最坏NRMSE / %',title='开发阶段代表，失败与退步保留');axes[1].set(ylim=(0,90),ylabel='同时通过全部要求 / 80',title='同一组规则覆盖全部开发输入');save(fig,'development-phases')
    fig,axes=plt.subplots(1,2,figsize=(14,5),layout='constrained')
    for i,s in enumerate(summaries):
        for j,c in enumerate(s['candidates']):
            axes[0].scatter(c['worst_nrmse']*100,c['worst_variation'],color=COLORS[i%4],s=40,label=labels[i] if j==0 else None)
    axes[0].axvline(5,c=COLORS[2],ls='--');axes[0].axhline(2,c=COLORS[2],ls='--');axes[0].set(xlabel='开发最坏NRMSE / %',ylabel='最坏动作变化率 / s',title='完整80输入的所有候选');axes[0].legend(fontsize=9)
    order=sorted(ids,key=lambda i:preview[i]['nrmse'])
    for items,label,c in ((baseline,'原PID',COLORS[0]),(preview,'冻结预见控制器',COLORS[1])):axes[1].plot(range(1,173),[100*items[i]['nrmse'] for i in order],label=label,c=c,lw=1.8)
    axes[1].axhline(5,c=COLORS[2],ls='--');axes[1].set(xlabel='按主选误差排序的全新输入',ylabel='NRMSE / %',title='172条同输入配对：排序不删除失败');axes[1].legend();save(fig,'fresh-all')
    fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained')
    metrics=(('nrmse',.05,'误差'),('input_variation_rate',2.,'动作'),('saturation',.1,'截断'))
    for j,(items,label,color) in enumerate(((baseline,'原PID',COLORS[0]),(preview,'冻结主选',COLORS[1]))):
        counts=[sum((r['metrics']['saturation_fraction'] if key=='saturation' else r[key])>limit for r in items.values()) for key,limit,_ in metrics]
        bars=axes[0].bar(np.arange(3)+(j-.5)*.35,counts,.35,label=label,color=color);axes[0].bar_label(bars,padding=3)
        axes[1].scatter([100*r['nrmse'] for r in items.values()],[r['input_variation_rate'] for r in items.values()],s=20,alpha=.6,label=label,color=color)
    axes[0].set_xticks(range(3),[m[2] for m in metrics]);axes[0].set(ylabel='违反要求的输入数量',title='绝对要求逐项检查');axes[0].legend();axes[1].axvline(5,c=COLORS[2],ls='--');axes[1].axhline(2,c=COLORS[2],ls='--');axes[1].set(xlabel='NRMSE / %',ylabel='动作变化率 / s',title='新输入误差与动作');axes[1].legend();save(fig,'fresh-requirements')
    fig,axes=plt.subplots(1,2,figsize=(14,5),layout='constrained');cs=[config(preview[i]) for i in ids]
    scatter=axes[0].scatter([c['plant']['mass_kg'] for c in cs],[c['conditions']['measurement_delay_s'] for c in cs],c=[100*preview[i]['nrmse'] for i in ids],cmap='viridis',s=42,vmin=0,vmax=5)
    fig.colorbar(scatter,ax=axes[0],label='NRMSE / %');axes[0].set(xlabel='真实质量（仅离线评分）/ kg',ylabel='固定测量延迟 / s',title='连续质量与全部6种延迟覆盖')
    axes[1].scatter([c['disturbance']['start_s'] for c in cs],[c['disturbance']['pulse_width_s'] for c in cs],c=[c['disturbance']['amplitude'] for c in cs],cmap='coolwarm',s=42,vmin=-2,vmax=2);axes[1].set(xlabel='扰动起点 / s',ylabel='脉冲宽度 / s',title='颜色表示真实注入力；不提供给控制器');save(fig,'fresh-coverage')
    def overlay(index,name):
        fig,axes=plt.subplots(3,1,figsize=(13,9),sharex=True,layout='constrained')
        for j,(items,label) in enumerate(((baseline,'原PID'),(preview,'冻结主选'))):
            v=raw(items[index]);t=v['time_s'];axes[0].plot(t,v['output'],lw=2,c=COLORS[j],label=label);axes[1].plot(t,v['reference']-v['output'],lw=1.8,c=COLORS[j]);axes[2].plot(t,v['applied_input'],lw=1.5,c=COLORS[j])
        axes[0].plot(t,v['reference'],'--',c='#777');axes[0].legend();axes[0].set_ylabel('输出 / m');axes[1].set_ylabel('误差 / m');axes[2].set(xlabel='时间 / s',ylabel='实际输入 / N')
        for ax in axes:ax.axvspan(0,.5,color='#ddd',alpha=.3)
        fig.suptitle(f'全新输入{index}：主选NRMSE {preview[index]["nrmse"]*100:.3f}%；0–0.5秒允许提前动作');save(fig,name)
    worst=max(ids,key=lambda i:preview[i]['nrmse']);overlay(worst,'fresh-worst')
    negative=[i for i in ids if config(preview[i])['disturbance']['amplitude']<0];positive=[i for i in ids if config(preview[i])['disturbance']['amplitude']>0]
    overlay(max(negative,key=lambda i:preview[i]['nrmse']),'negative-worst');overlay(max(positive,key=lambda i:preview[i]['nrmse']),'positive-worst')
    no=[i for i in ids if preview[i]['family']=='no_load'];overlay(max(no,key=lambda i:preview[i]['input_variation_rate']),'no-load-worst-action')
    fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained')
    for j,(items,label) in enumerate(((baseline,'原PID'),(preview,'冻结主选'))):
        axes[0].hist([r['metrics']['input_total_variation_V'] for r in items.values()],bins=24,alpha=.55,color=COLORS[j],label=label)
        axes[1].plot(sorted(100*r['bound_occupancy'] for r in items.values()),c=COLORS[j],label=label,lw=2)
    axes[0].axvline(115,c=COLORS[2],ls='--');axes[0].set(xlabel='评价窗实际输入总变化量 / N',ylabel='输入数量',title='5N条件下2/s对应115N');axes[0].legend();axes[1].set(xlabel='各自按占用排序的输入',ylabel='实际输入处于±5N的时间占比 / %',title='有界优化零外部截断仍可能触边');axes[1].legend();save(fig,'fresh-actions')
    fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained');true=[c['plant']['mass_kg'] for c in cs];est=[preview[i]['estimated_mass'] for i in ids]
    axes[0].scatter(true,est,c=COLORS[1],s=25,alpha=.6);axes[0].plot([.5,1.8],[.5,1.8],'--',c='#888');axes[0].set(xlabel='真实质量（离线）/ kg',ylabel='历史测量估计并冻结的质量 / kg',title='质量估计来自53个名义模型')
    weights=[]
    for i in ids:
        with (BASE/preview[i]['trace_file']).with_name('observer.csv').open(encoding='utf-8') as f:obs=list(csv.DictReader(f))
        weights.append(max(float(v.get('effective_move_weight',preview[i]['controller']['move_weight'])) for v in obs))
    axes[1].scatter(est,weights,c=COLORS[1],s=25,alpha=.6);axes[1].set(xlabel='估计质量 / kg',ylabel='该输入的最大动作代价系数',title='冻结主选的动作代价，可为常量或估计调度');save(fig,'mass-estimate-and-cost')
    r=preview[worst];v=raw(r)
    with (BASE/r['trace_file']).with_name('observer.csv').open(encoding='utf-8') as f:obs=list(csv.DictReader(f))
    fig,axes=plt.subplots(3,1,figsize=(13,8),sharex=True,layout='constrained');t=v['time_s'][:-1]
    axes[0].plot(t,v['disturbance'][:-1],label='真实注入，仅离线',c=COLORS[0]);axes[0].plot(t,[float(x['estimated_disturbance']) for x in obs],label='历史测量估计',c=COLORS[1]);axes[0].legend();axes[0].set_ylabel('负载 / N')
    axes[1].plot(t,[float(x['action_cost_confidence']) if 'action_cost_confidence' in x else 1-float(x.get('posterior_quiet',1)) for x in obs],c=COLORS[1]);axes[1].set_ylabel('估计证据强度（未校准）')
    axes[2].plot(t,[float(x.get('effective_move_weight',r['controller']['move_weight'])) for x in obs],c=COLORS[1]);axes[2].set(xlabel='时间 / s',ylabel='有效动作代价',title='全部依赖历史估计，不使用真实未来负载');save(fig,'ongoing-load-cost')
    fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained')
    groups=('interior','corners','no_load')
    for j,items in enumerate((baseline,preview)):
        vals=[100*max(r['nrmse'] for r in items.values() if r['family']==g) for g in groups]
        bars=axes[0].bar(np.arange(3)+(j-.5)*.35,vals,.35,color=COLORS[j],label=('原PID','冻结主选')[j]);axes[0].bar_label(bars,fmt='%.2f',padding=3)
    axes[0].axhline(5,c=COLORS[2],ls='--');axes[0].set_xticks(range(3),('128内部输入','32角点','12无扰动'));axes[0].set(ylabel='组内最坏NRMSE / %',title='全部分组保留');axes[0].legend()
    energies=[]
    for i in ids:
        c=config(preview[i]);v=raw(preview[i]);start=c['disturbance']['start_s'];end=start+c['disturbance']['pulse_width_s'];t=v['time_s'];energy=(v['reference']-v['output'])**2*v['interval_s']
        energies.append([float(np.nansum(energy[(t>=max(.5,lo)-1e-12)&(t<hi-1e-12)])) for lo,hi in ((.5,start),(start,end),(end,12.))])
    bars=axes[1].bar(('脉冲前','脉冲中','脉冲后'),np.mean(energies,axis=0),color=COLORS[:3]);axes[1].bar_label(bars,fmt='%.4f',padding=3);axes[1].set(ylabel='平均平方误差能量 / m²s',title='描述分区，不解释为因果贡献');save(fig,'fresh-groups-and-windows')
    if suffix:
        first=read(BASE/'validation/summary.json');fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained')
        rounds=[read(BASE/f'validation{s}/summary.json') for s in ('','-r2','-r3','-r4')[:round_number]];names=[f'第{i+1}次冻结' for i in range(round_number)]
        bars=axes[0].bar(names,[v['preview_passes'] for v in rounds],color=COLORS[:round_number]);axes[0].bar_label(bars,padding=3);axes[0].set(ylim=(0,190),ylabel='新输入同时通过 / 172',title='每次失败保留，每次更换全部新输入')
        bars=axes[1].bar(names,[100*v['preview_worst_nrmse'] for v in rounds],color=COLORS[:round_number]);axes[1].bar_label(bars,fmt='%.4f',padding=3);axes[1].axhline(5,c=COLORS[2],ls='--');axes[1].set(ylabel='各批新输入最坏NRMSE / %',title='输入不同，不能直接解释为同输入收益');save(fig,'fresh-rounds')
        old={r['case_index']:r for r in read(BASE/'validation/results.json') if r['method']=='preview'}
        final_phase=selected.get('development_folder',selected['phase']+'/full' if 'phase' in selected else 'fresh-correction/full')
        corrected={r['case_index']-80:r for r in read(BASE/final_phase/'results.json') if r['candidate_id']==selected['chosen']['candidate_id'] and r['case_index']>=80}
        fig,axes=plt.subplots(1,2,figsize=(14,5),layout='constrained')
        for j,(items,label) in enumerate(((old,'首次冻结主选'),(corrected,'再开发主选'))):
            axes[0].plot(ids,[100*items[i]['nrmse'] for i in ids],c=COLORS[j],label=label,lw=1.6)
            axes[1].plot(ids,[items[i]['input_variation_rate'] for i in ids],c=COLORS[j],label=label,lw=1.6)
        axes[0].axhline(5,c=COLORS[2],ls='--');axes[1].axhline(2,c=COLORS[2],ls='--');axes[0].set(ylabel='NRMSE / %',title='首次172条已转为开发：同输入修复');axes[1].set(ylabel='动作变化率 / s',title='这是再开发对照，不是第二批新验收')
        for ax in axes:ax.set_xlabel('首次检查输入编号');ax.legend()
        save(fig,'observed-failure-correction')
        if selected.get('factory_module')=='preview_consistent_pulse_mpc':
            cid=selected['chosen']['candidate_id'];oldwin={r['case_index']:r for r in read(BASE/'windowed/full/results.json') if r['candidate_id']==cid}
            repaired={r['case_index']:r for r in read(BASE/'consistent/full/results.json') if r['candidate_id']==cid}
            assert set(oldwin)==set(repaired) and all(oldwin[i]['input_sha256']==repaired[i]['input_sha256'] for i in oldwin)
            fig,axes=plt.subplots(1,2,figsize=(14,5),layout='constrained')
            for j,(items,label) in enumerate(((oldwin,'同窗口，旧候选筛选'),(repaired,'同窗口，排除过期假设'))):
                axes[0].plot(sorted(items),[100*items[i]['nrmse'] for i in sorted(items)],c=COLORS[j],label=label,lw=1.4)
                axes[1].plot(sorted(items),[items[i]['input_variation_rate'] for i in sorted(items)],c=COLORS[j],label=label,lw=1.4)
            axes[0].axhline(5,c=COLORS[2],ls='--');axes[1].axhline(2,c=COLORS[2],ls='--')
            axes[0].set(ylabel='NRMSE / %',title='252条已观察输入：同窗口、同系数修正筛选');axes[1].set(ylabel='动作变化率 / s',title='修改前后动作代价完整保留')
            for ax in axes:ax.set_xlabel('开发输入编号');ax.legend(fontsize=9)
            save(fig,'bounded-hypothesis-repair')
    longs=read(BASE/f'long{suffix}/results.json');fig,axes=plt.subplots(2,1,figsize=(13,8),sharex=True,layout='constrained')
    for r in longs:
        v=raw(r);axes[0].plot(v['time_s'],v['reference']-v['output'],lw=1,alpha=.7);axes[1].plot(v['time_s'],v['applied_input'],lw=.8,alpha=.7)
    axes[0].axhline(.01,c=COLORS[2],ls='--');axes[0].axhline(-.01,c=COLORS[2],ls='--');axes[0].set(ylabel='误差 / m',title='12条120秒单脉冲/无扰动检查，长时有限证据');axes[1].set(xlabel='时间 / s',ylabel='实际输入 / N');save(fig,'long-recovery')
    fig,ax=plt.subplots(figsize=(12,5),layout='constrained');bars=ax.bar(range(12),[r['tail_max_error'] for r in longs],color=COLORS[1]);ax.bar_label(bars,fmt='%.5f',padding=3);ax.axhline(.01,c=COLORS[2],ls='--');ax.set_xticks(range(12),[str(r['case_index']) for r in longs]);ax.set(xlabel='长时输入编号',ylabel='最后10秒最大绝对误差 / m',title='恢复门槛与12秒NRMSE门槛分别检查');save(fig,'long-tail')
    records=[r for _,rows in allsets for r in rows];regressions=[i for i in ids if preview[i]['nrmse']>baseline[i]['nrmse']]
    summary=dict(user_approved_maximum_delay=.1,input_limit=5.,target=.05,development_cases=selected['chosen']['cases'],fresh_cases=172,
        development_passed=selected['chosen']['passes']==selected['chosen']['cases'],fresh_passed=validation['preview_passes']==172,
        long_passed=long['recovery_passes']==12,finite_study_passed=selected['chosen']['passes']==selected['chosen']['cases'] and validation['preview_passes']==172 and long['recovery_passes']==12,
        chosen=selected['chosen'],fresh=validation,long=long,new_research_executions=len(records),software_feedback_executions=software['feedback_executions'],software_ledger=software,
        full_raw_research_trajectories=len(records),paired_error_regressions=regressions,
        preview_fresh_mean_nrmse=float(np.mean([r['nrmse'] for r in preview.values()])),baseline_fresh_mean_nrmse=float(np.mean([r['nrmse'] for r in baseline.values()])),
        max_fresh_bound_occupancy=max(r['bound_occupancy'] for r in preview.values()),max_fresh_external_clipping=max(r['metrics']['saturation_fraction'] for r in preview.values()),
        independent_physical_max=max(a['max_physical_error'] for a in audits),independent_QP_max=max(a['max_sampled_QP_input_error'] for a in audits),
        independent_QP_checks=sum(a['sampled_QP_checks'] for a in audits),causal_prefix_pairs=sum(a['causal_prefix_pairs'] for a in audits),
        independent_MHE_decision_checks=sum(a.get('direct_MHE_decision_checks',0) for a in audits),
        complete_KF_replay_records=sum(a.get('complete_KF_replay_records',0) for a in audits),
        max_independent_KF_replay_error=max(a.get('max_KF_replay_error',0) for a in audits),
        figure_pairs=len(figures),figures=figures,product_source_changed=False,full_product_tests_rerun=False,
        active_round=round_number,first_fresh_validation=read(BASE/'validation/summary.json'),
        failed_fresh_validations=[read(BASE/f'validation{s}/summary.json') for s in ('','-r2','-r3')[:round_number-1]],
        sampled_epigraph_QPs=sum(a.get('sampled_epigraph_QPs',0) for a in audits),sampled_force_MHE_QPs=sum(a.get('sampled_force_MHE_QPs',0) for a in audits),
        sampled_posterior_state_checks=sum(a.get('sampled_posterior_state_checks',0) for a in audits),
        scope='Finite synthetic single-pulse study; not continuous-domain, hardware or general robust stability guarantee')
    (OUT/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    table=''
    for label,rows in allsets:
        for r in rows:table+=f'<tr><td>{html.escape(label)}</td><td>{r["candidate_id"]}</td><td>{r["case_index"]}</td><td>{r["method"]}</td><td>{r["nrmse"]*100:.3f}%</td><td>{r["passed"]}</td><td><a href="../{r["trace_file"]}">CSV</a></td></tr>'
    images=''.join(f'<figure><a href="figures/{n}.svg"><img src="figures/{n}.png" alt="{n}"></a></figure>' for n in figures)
    history_names=('', '-r2', '-r3')[:round_number-1]
    history_links=' · '.join(f'<a href="../validation{s}/summary.json">第{i}批失败记录</a>' for i,s in enumerate(history_names,1))
    history_counts='、'.join(f"{r['preview_passes']}/172" for r in summary['failed_fresh_validations'])
    (OUT/'report.html').write_text(f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>0.10秒／5N严格研究验收</title><style>body{{font:17px/1.8 "Microsoft YaHei",sans-serif;background:#11151b;color:#e0e7ee;max-width:1400px;margin:24px auto;padding:0 24px}}a{{color:#7ac9df}}img{{width:100%}}figure{{margin:28px 0}}td{{padding:5px;border-bottom:1px solid #46515a}}</style><h1>0.10秒／5N，第{round_number}次冻结验收</h1><p>开发主选{selected['chosen']['passes']}/{selected['chosen']['cases']}，全新输入{validation['preview_passes']}/172，120秒恢复{long['recovery_passes']}/12。新输入最坏NRMSE {100*validation['preview_worst_nrmse']:.4f}%，最坏动作变化率{validation['preview_worst_variation']:.4f}/s。</p><p>先前冻结验收通过数为{history_counts}，失败轨迹与冻结数据完整保留。当前验收覆盖声明的合成仿真工况。共{len(records)}条研究轨迹经独立复核，另有{software['feedback_executions']}次软件反馈检查。</p><p><a href="summary.json">完整汇总</a> · <a href="../../../docs/PREVIEW_TENTH_SECOND_RESULTS.md">方法、冻结依据与限制</a> · <a href="../frozen{suffix}/selection.json">冻结参数</a> · {history_links}</p>{images}<h2>全部研究轨迹</h2><table>{table}</table></html>''',encoding='utf-8')
    print(json.dumps({k:v for k,v in summary.items() if k not in ('chosen','figures')},ensure_ascii=False))
if __name__=='__main__':main()
