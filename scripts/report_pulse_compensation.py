"""Report joint-goal rejection transparently; preserve every raw development run."""
import csv,html,json,shutil
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs/pulse-compensation-2026-11-02';PHASE=OUT/'observer_fixed_pid'
COLORS=('#647b92','#c98a46','#198675')
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
def trace(r):
    with (PHASE/'development'/r['trace_file']).open(encoding='utf-8') as f:
        return [{k:float(v) if v else np.nan for k,v in row.items() if k not in ('action_taken','transition_completed')} for row in csv.DictReader(f)]
def main():
    assert read(PHASE/'independent-audit.json')['passed'] and read(OUT/'selection-audit.json')['passed']
    assert read(PHASE/'decision.json')['outcome']=='no_development_candidate'
    if (OUT/'figures').exists():raise FileExistsError(OUT/'figures')
    (OUT/'figures').mkdir();records=read(PHASE/'development/results.json');plan=read(OUT/'plan.json')
    screens=read(PHASE/'linear-screen.json')['candidates'];decisions=read(PHASE/'development-decision.json')
    ids=sorted({r['candidate_id'] for r in records});names=['Current baseline']+[f'Candidate {i}' for i in ids[1:]]
    summaries=[]
    for cid in ids:
        rows=[r for r in records if r['candidate_id']==cid];s=next(s for s in screens if s['candidate_id']==cid)
        summaries.append(dict(candidate_id=cid,parameters=plan['phases'][0]['candidates'][cid]['parameters'],
                              unmet=sum(bool(r['issues']) for r in rows),mean_nrmse=float(np.mean([r['metrics']['normalized_rmse'] for r in rows])),
                              worst_nrmse=max(r['metrics']['normalized_rmse'] for r in rows),
                              mean_action=float(np.mean([r['metrics']['input_variation_rate'] for r in rows])),
                              minimum_decay_per_s=s['worst_decay_rate_per_s']))
    figures=[];plt.rcParams.update({'font.size':11,'axes.titleweight':'bold','axes.labelweight':'bold'})
    def save(fig,name):
        for ax in fig.axes:ax.grid(alpha=.15)
        for ext in ('png','svg'):
            path=OUT/f'figures/{name}.{ext}';fig.savefig(path,dpi=170);dst=ROOT/f'docs/design/pulse-compensation-{name}.{ext}'
            if dst.exists():raise FileExistsError(dst)
            shutil.copyfile(path,dst)
        figures.append(name);plt.close(fig)
    fig,axes=plt.subplots(2,3,figsize=(16,9),layout='constrained')
    for ax,key,label in zip(axes.flat,('unmet','mean_nrmse','worst_nrmse','minimum_decay_per_s','mean_action'),
                            ('Unmet / 240 observed inputs','Mean NRMSE','Worst NRMSE','Worst finite-grid decay / s','Mean action variation / s')):
        bars=ax.bar(names,[s[key] for s in summaries],color=COLORS);ax.bar_label(bars,fmt='%.0f' if key=='unmet' else '%.4f',padding=3);ax.set_title(label);ax.margins(y=.17)
    bars=axes[1,2].bar(['Proposed','Schur','Decay floor','All short gates'],[32,11,3,0],color=['#647b92','#7d99aa','#c98a46','#198675']);axes[1,2].bar_label(bars,padding=3);axes[1,2].set_title('Candidate screening\nBaseline included in first three counts',fontsize=11)
    fig.suptitle('v1.1 requires accuracy and stability together: no new candidate accepted');save(fig,'joint-goals')
    fig,axes=plt.subplots(2,2,figsize=(13,9),layout='constrained')
    for column,family in enumerate(('fresh_domain','boundary')):
        for row,metric in enumerate(('unmet','mean_nrmse')):
            values=[]
            for cid in ids:
                rs=[r for r in records if r['candidate_id']==cid and r['family']==family]
                values.append(sum(bool(r['issues']) for r in rs) if metric=='unmet' else np.mean([r['metrics']['normalized_rmse'] for r in rs]))
            ax=axes[row,column];bars=ax.bar(names,values,color=COLORS);ax.bar_label(bars,fmt='%.0f' if row==0 else '%.4f',padding=3);ax.margins(y=.15);ax.set_title(f'{family}: '+('unmet' if row==0 else 'mean NRMSE'))
    fig.suptitle('All groups are observed development data: 192 domain + 48 boundary');save(fig,'development-groups')
    fig,axes=plt.subplots(1,2,figsize=(14,5),layout='constrained')
    schur=[s for s in screens if s['schur_passed']]
    for s in schur:
        p=plan['phases'][0]['candidates'][s['candidate_id']]['parameters'];axes[0].scatter(s['worst_decay_rate_per_s'],p['dob_gain'],s=80 if s['passed'] else 35,c='#198675' if s['passed'] else '#b8bec5',marker='o' if p['nominal_mass']==.5 else '^');axes[0].annotate(str(s['candidate_id']),(s['worst_decay_rate_per_s'],p['dob_gain']),xytext=(4,4),textcoords='offset points',fontsize=8)
    axes[0].axvline(plan['minimum_decay_rate_per_s'],c='#c98a46',ls='--');axes[0].set(xlabel='Minimum full-grid decay / s',ylabel='Disturbance compensation gain',title='11 Schur candidates; 3 meet current decay floor')
    for i,s in enumerate(summaries):axes[1].scatter(s['mean_nrmse'],s['mean_action'],s=100,c=COLORS[i],label=names[i])
    axes[1].set(xlabel='Mean NRMSE',ylabel='Mean action variation / s',title='Smoother action does not guarantee smaller error');axes[1].legend();save(fig,'stability-tradeoff')
    base={r['stimulus_sha256']:r for r in records if r['candidate_id']==0}
    for cid in ids[1:]:
        rs=[r for r in records if r['candidate_id']==cid];regressed=[r for r in rs if r['issues'] and not base[r['stimulus_sha256']]['issues']]
        chosen=max(regressed or rs,key=lambda r:r['metrics']['normalized_rmse']-base[r['stimulus_sha256']]['metrics']['normalized_rmse'])
        fig,axes=plt.subplots(3,1,figsize=(12,9),sharex=True,layout='constrained')
        for i,r in enumerate((base[chosen['stimulus_sha256']],chosen)):
            rows=trace(r);times=[x['time_s'] for x in rows]
            axes[0].plot(times,[x['output'] for x in rows],c=COLORS[i],lw=1.8,label='Baseline' if i==0 else f'Candidate {cid}')
            axes[1].plot(times,[x['reference']-x['output'] for x in rows],c=COLORS[i],lw=1.5)
            axes[2].plot(times,[x['applied_input'] for x in rows],c=COLORS[i],lw=1.5)
        axes[0].axhline(.5,c='#aaa',ls='--');axes[0].legend();axes[0].set_ylabel('Output / m');axes[1].set_ylabel('Error / m');axes[2].set(ylabel='Applied input / N',xlabel='Time / s')
        fig.suptitle(f"A retained regression: candidate {cid}, {chosen['case_id']}");save(fig,f'regression-c{cid}')
    fig,axes=plt.subplots(1,3,figsize=(16,5),layout='constrained')
    for ax,cid,name in zip(axes,ids,names):
        rs=[r for r in records if r['candidate_id']==cid];scatter=ax.scatter([r['run_config']['plant']['mass_kg'] for r in rs],[r['run_config']['conditions']['measurement_delay_s'] for r in rs],c=[r['metrics']['normalized_rmse'] for r in rs],vmin=.1,vmax=.5,cmap='magma',s=25,alpha=.7);ax.set(title=name,xlabel='Mass / kg',ylabel='Measurement delay / s')
    fig.colorbar(scatter,ax=axes,label='NRMSE');save(fig,'observed-input-map')
    summary=dict(outcome='no_replacement',new_research_runs=720,proposed=32,schur=11,decay_accepted=3,
                 summaries=summaries,short_eligible=0,new_validation_started=False,current_preset_unchanged=True,figure_pairs=len(figures),figures=figures,
                 scope='Observed development data with original test task; no new controller generalization claim')
    write(OUT/'summary.json',summary)
    rows=''.join(f'<tr><td><a href="observer_fixed_pid/development/{r["trace_file"]}">{r["case_id"]}</a></td><td>{r["metrics"]["normalized_rmse"]:.5f}</td><td>{"超标" if r["issues"] else "达标"}</td></tr>' for r in records)
    images=''.join(f'<figure><a href="figures/{name}.svg"><img src="figures/{name}.png"></a></figure>' for name in figures)
    (OUT/'report.html').write_text(f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>v1.1误差与稳定性联合门槛</title>
<style>body{{font:17px/1.8 "Microsoft YaHei",sans-serif;max-width:1400px;margin:24px auto;padding:0 24px;background:#11151b;color:#e1e7ee}}a{{color:#7ac9df}}img{{width:100%}}figure{{margin:28px 0}}td{{padding:5px;border-bottom:1px solid #43505a}}</style>
<h1>固定外层PID的观测参数整定：无合格替换候选</h1><p>v1.1主线为减少误差、提高控制精度、增强稳定性。32组预声明参数中11组通过Schur有限网格，3组含基线达到当前衰减下限；720次开发仿真后无新方案同时满足误差门槛。保留当前候选49，不启用新种子验收。</p>
<p>当前基线在240项已观察输入上77项超标、平均NRMSE 0.234269。候选2为85项、0.241221；候选9总数仍77项，域内少1项而边界多1项，平均误差0.236788。最坏误差和动作可能改善，但没有因此忽略整体误差退步。</p>
<p><a href="summary.json">完整汇总</a> · <a href="protocol.md">冻结协议</a> · <a href="selection-audit.json">910个筛选点和门槛独立核对</a> · <a href="observer_fixed_pid/independent-audit.json">720次独立回放</a> · <a href="../../docs/PULSE_COMPENSATION_RESULTS.md">结果说明</a></p>{images}
<h2>全部720条原始轨迹</h2><table><tr><th>原始CSV</th><th>NRMSE</th><th>要求检查</th></tr>{rows}</table></html>''',encoding='utf-8')
    table='\n'.join(f"| {'当前基线' if s['candidate_id']==0 else '候选'+str(s['candidate_id'])} | {s['unmet']} | {s['mean_nrmse']:.6f} | {s['worst_nrmse']:.6f} | {s['minimum_decay_per_s']:.6f} | {s['mean_action']:.6f} |" for s in summaries)
    (ROOT/'docs/PULSE_COMPENSATION_RESULTS.md').write_text(f'''# v1.1误差、精度与稳定性：固定外层PID的首轮补偿整定

2026-11-02。[用户确认的版本目标](V1_1_ACCURACY_STABILITY_GOALS.md)已写入路线。本轮按既有control-stability-research及experimental-design skill，先冻结[有限候选、预算与验收规则](PULSE_COMPENSATION_PROTOCOL.md)，再运行开发。

32组固定观测参数中11组通过完整有限网格Schur检查；要求模态衰减不低于当前基线0.141508/s后仅剩3组（含基线）。全部3组在原240个已观察输入上比较，共720次新仿真。两项非基线均未通过误差门槛，所以保留当前配置，没有执行新的验证输入，没有新预设或新发布。

| 方案 | 越限 / 240 | 平均NRMSE | 最坏NRMSE | 最小有限网格衰减 / s | 平均动作变化率 / s |
|---|---:|---:|---:|---:|---:|
{table}

候选2的观测带宽4、补偿比例0.1、名义质量0.75；候选9为6、0.1、0.5；当前基线为6、0.25、0.5。所有外层PID、参考、阈值、噪声、输入限幅和时间窗保留。名义质量是固定设计值，不读取真实质量。

候选9将历史域内分组越限49→48，同时历史边界28→29，总数未减少；两个分组的平均误差也都增加。候选2虽动作更平稳、最坏误差略低，但总越限77→85、平均误差增加。240项是开发数据，不是上轮160项独立验证的同一统计口径；不能拿77与53跨数据集直接判断进退。

![多目标门槛](design/pulse-compensation-joint-goals.png)

本轮说明在这个有限集合中，单独改变观测器仍不足以同时改善误差与保持当前稳定性要求。不推出所有观测器参数都无效，也不能据此直接认定反馈必须修改。下一项适合另立有上限的观测补偿与外层反馈联合设计，保留当前全部门槛，不在本轮失败后悄悄扩大搜索范围。

独立Python3.9环境不导入产品模块，复核720次控制器/观测器递推、输入限幅、评价指标及物理对象回放；另独立重建全部910个已检查内部筛选点的矩阵，最大谱半径差约1.35×10⁻¹⁴，并复核选择评分和无候选结论。另保存160个完整矩阵供复现。有限模型与开发仿真均不构成连续域、饱和全局或硬件稳定证明。

保存{len(figures)}组PNG/SVG和全部轨迹：[可视报告](../outputs/pulse-compensation-2026-11-02/report.html)、[汇总](../outputs/pulse-compensation-2026-11-02/summary.json)、[筛选与选择审计](../outputs/pulse-compensation-2026-11-02/selection-audit.json)、[独立回放](../outputs/pulse-compensation-2026-11-02/observer_fixed_pid/independent-audit.json)。未修改产品代码，既有267项回归测试结果仍作为此前基线检查记录，不把本轮研究称为新版本全量测试。
''',encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__':main()
