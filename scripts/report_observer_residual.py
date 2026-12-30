"""Save diagnostic figures and all 160 paired source/intervention links."""
import csv,html,json,shutil
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs/observer-residual-diagnosis-2026-11-02'
SOURCE=ROOT/'outputs/compensation-followup-2026-11-02/pid_dob_followup'
COLORS=('#647b92','#138675','#b079bf','#c28a3d','#c85f57','#488ec2')
LABELS=['Original','Noise off','Pulse off','Both off','Delay off','Matched nominal*']
TREATMENTS=['original','noise_off','pulse_off','both_off','delay_off','matched_nominal']
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def trace(folder,r):
    with (folder/r['trace_file']).open(encoding='utf-8') as f:
        return [{k:float(v) if v else np.nan for k,v in row.items() if k not in ('action_taken','transition_completed')} for row in csv.DictReader(f)]
def main():
    if (OUT/'figures').exists():raise FileExistsError(OUT/'figures')
    (OUT/'figures').mkdir();a=read(OUT/'analysis.json');cases=a['cases'];cohorts=a['cohorts'];figures=[]
    original={r['case_id']:r for r in read(SOURCE/'validation/results.json') if r['candidate_id']==1}
    diag={(r['original_case_id'],r['family']):r for r in read(OUT/'counterfactuals/results.json')}
    plt.rcParams.update({'font.size':11,'axes.titleweight':'bold','axes.labelweight':'bold'})
    def save(fig,name):
        for ax in fig.axes:ax.grid(alpha=.15)
        for ext in ('png','svg'):
            p=OUT/f'figures/{name}.{ext}';fig.savefig(p,dpi=170)
            dst=ROOT/f'docs/design/observer-residual-{name}.{ext}'
            if dst.exists():raise FileExistsError(dst)
            shutil.copyfile(p,dst)
        figures.append(name);plt.close(fig)
    def summary(cohort,t):return cohort['original'] if t=='original' else cohort['treatments'][t]
    fig,axes=plt.subplots(1,2,figsize=(15,5),layout='constrained')
    for ax,key,title in zip(axes,('all_160','remaining_53'),('All 160 observed inputs','Only the original 53 failures')):
        values=[summary(cohorts[key],t)['unmet'] for t in TREATMENTS]
        bars=ax.bar(LABELS,values,color=COLORS);ax.bar_label(bars,padding=3);ax.tick_params(axis='x',rotation=25);ax.set(title=title,ylabel='Unmet cases');ax.margins(y=.14)
    fig.suptitle('Diagnostic task interventions, not new-controller validation | * offline true-model information');save(fig,'diagnostic-counts')
    fig,axes=plt.subplots(1,2,figsize=(14,5),layout='constrained')
    for ax,metric,title in zip(axes,('mean_nrmse','mean_action'),('Mean NRMSE','Mean normalized action variation / s')):
        values=[summary(cohorts['all_160'],t)[metric] for t in TREATMENTS];bars=ax.bar(LABELS,values,color=COLORS)
        ax.bar_label(bars,fmt='%.3f',padding=3);ax.tick_params(axis='x',rotation=25);ax.set_title(title);ax.margins(y=.16)
    fig.suptitle('Noise barely changes tracking error, but substantially changes action variation');save(fig,'error-action')
    fig,axes=plt.subplots(1,2,figsize=(14,5),layout='constrained')
    buckets=a['mass_delay_buckets'];bars=axes[0].bar(['Other m / short d','Other m / long d','Large m / short d','Large m / long d'],[b['unmet']/b['n'] for b in buckets],color=COLORS[:4])
    axes[0].bar_label(bars,labels=[f"{b['unmet']}/{b['n']}" for b in buckets],padding=3);axes[0].set_ylim(0,1);axes[0].tick_params(axis='x',rotation=17);axes[0].set_title('Observed-input association; not field failure probability')
    s=axes[1].scatter([c['point']['plant.mass_kg'] for c in cases],[c['point']['conditions.measurement_delay_s'] for c in cases],c=[c['nrmse'] for c in cases],cmap='magma',s=45,edgecolors=['#f22' if c['regressed'] else 'none' for c in cases]);fig.colorbar(s,ax=axes[1],label='NRMSE')
    axes[1].axvline(1.475,c='#aaa',ls=':');axes[1].axhline(.2,c='#aaa',ls=':');axes[1].set(xlabel='Mass / kg',ylabel='Measurement delay / s',title='All 160 cases, regressions outlined red');save(fig,'mass-delay')
    fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained');bottom=np.zeros(3);keys=['all_160','remaining_53','regressed_2']
    for i,key in enumerate(('before_pulse','during_pulse','after_pulse')):
        values=np.array([cohorts[k]['pooled_energy_fraction'][key] for k in keys]);axes[0].bar(['All 160','Remaining 53','Regressed 2'],values,bottom=bottom,label=key.replace('_',' '),color=COLORS[i]);bottom+=values
    axes[0].set(ylabel='Share of pooled squared-error energy',title='Time partitions are descriptive, not causal attribution');axes[0].legend(fontsize=9)
    for isfailed,marker in ((False,'o'),(True,'^')):
        rs=[c for c in cases if c['unmet']==isfailed];axes[1].scatter([c['nrmse'] for c in rs],[c['reference_first_2s_fraction'] for c in rs],marker=marker,s=22,alpha=.6,label='Unmet' if isfailed else 'Met')
    axes[1].set(xlabel='Original NRMSE',ylabel='Energy share in first 2 s after reference step',title='Reference transient still consumes error budget');axes[1].legend();save(fig,'energy-windows')
    fig,axes=plt.subplots(1,2,figsize=(14,5),layout='constrained')
    for ax,cohort in zip(axes,('all_160','remaining_53')):
        rs=cases if cohort=='all_160' else [c for c in cases if c['unmet']]
        values=[[c['nrmse']**2-c['intervention_nrmse'][t]**2 for c in rs] for t in ('noise_off','pulse_off','delay_off','matched_nominal')]
        ax.boxplot(values,tick_labels=['Noise off','Pulse off','Delay off','Matched nominal*'],showfliers=True);ax.axhline(0,c='#888',ls=':');ax.set(title=cohort,ylabel='Paired normalized MSE change (original - treatment)')
    fig.suptitle('Signed paired effects retained; saturation permits interactions, not additive shares');save(fig,'paired-effects')
    remaining=sorted((c for c in cases if c['unmet']),key=lambda c:c['nrmse'],reverse=True)
    fig,ax=plt.subplots(figsize=(12,15),layout='constrained');matrix=np.array([[c['nrmse']]+[c['intervention_nrmse'][t] for t in TREATMENTS[1:]] for c in remaining])
    im=ax.imshow(matrix,aspect='auto',cmap='RdYlGn_r',vmin=.1,vmax=.45);fig.colorbar(im,ax=ax,label='NRMSE; requirement <= 0.25')
    ax.set_xticks(range(6),LABELS,rotation=20);ax.set_yticks(range(53),[c['case_id'].removeprefix('c1_') for c in remaining],fontsize=7);ax.set_title('All 53 remaining failures; complete CSV links in report');save(fig,'remaining-53')
    def overlay(cid,name,title):
        selected=['original','pulse_off','delay_off','matched_nominal'];fig,axes=plt.subplots(3,1,figsize=(12,9),sharex=True,layout='constrained')
        for i,t in enumerate(selected):
            record=original[cid] if t=='original' else diag[cid,t];rows=trace(SOURCE/'validation' if t=='original' else OUT/'counterfactuals',record)
            times=[x['time_s'] for x in rows]
            for ax,key in zip(axes,('output','applied_input','disturbance')):ax.plot(times,[x[key] for x in rows],lw=1.7,c=COLORS[i],label=t)
        r=original[cid];start=r['run_config']['disturbance']['start_s'];stop=start+r['run_config']['disturbance']['pulse_width_s']
        for ax in axes:ax.axvspan(start,stop,color='#c28a3d',alpha=.12)
        axes[0].axhline(.5,c='#aaa',ls='--');axes[0].set_ylabel('Output / m');axes[1].set_ylabel('Applied input / N');axes[2].set(ylabel='Injected load / N',xlabel='Time / s');axes[0].legend(ncol=2)
        fig.suptitle(title+'\nCounterfactual task/model changes; matched_nominal is offline only');save(fig,name)
    for i,c in enumerate((c for c in cases if c['regressed']),1):overlay(c['case_id'],f'regression-{i}',f"Regression {i}: {c['case_id']} | original NRMSE {c['nrmse']:.4f}")
    worst=remaining[0];overlay(worst['case_id'],'worst-case',f"Worst remaining case: {worst['case_id']}")
    fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained')
    for ax,key,title in zip(axes,('oscillatory_decay_per_s','oscillatory_frequency_hz'),('Least-decaying complex internal mode / s','Corresponding oscillation frequency / Hz')):
        rows=a['finite_internal_grid'];masses=sorted({r['mass_kg'] for r in rows});delays=sorted({r['delay_s'] for r in rows})
        data=np.array([[next(r[key] for r in rows if r['mass_kg']==m and r['delay_s']==d) for d in delays] for m in masses]);im=ax.imshow(data,origin='lower',aspect='auto',extent=[-.01,.31,.3375,1.9625]);fig.colorbar(im,ax=ax);ax.set(xlabel='Known fixed measurement delay / s',ylabel='Mass / kg',title=title)
    fig.suptitle('Recomputed from previously audited complete internal matrices; finite grid only');save(fig,'oscillatory-modes')
    fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained')
    ratio=[c['prediction_rmse_m']/c['available_sensor_rmse_m'] for c in cases]
    im=axes[0].scatter([c['point']['plant.mass_kg'] for c in cases],[c['point']['conditions.measurement_delay_s'] for c in cases],c=ratio,cmap='viridis',s=35);fig.colorbar(im,ax=axes[0],label='Prediction RMSE / available sensor RMSE');axes[0].set(xlabel='Mass / kg',ylabel='Delay / s',title='Estimator accuracy, truth used offline only')
    axes[1].scatter([abs(c['point']['disturbance.amplitude']) for c in cases],[c['nrmse']**2-c['intervention_nrmse']['pulse_off']**2 for c in cases],s=30,c=[c['point']['disturbance.pulse_width_s'] for c in cases],cmap='plasma');axes[1].axhline(0,c='#aaa',ls=':');axes[1].set(xlabel='Pulse magnitude / N',ylabel='Original - no-pulse normalized MSE',title='Pulse effect can help or hurt tracking');save(fig,'prediction-pulse')
    c=max(cases,key=lambda c:c['blind_max_output_deviation_m']);r=original[c['case_id']];x=trace(SOURCE/'validation',r);y=trace(OUT/'counterfactuals',diag[c['case_id'],'pulse_off'])
    start=r['run_config']['disturbance']['start_s'];arrival=c['first_possible_pulse_information_s'];mask=[i for i,row in enumerate(x[:-1]) if start-.15<=row['time_s']<=arrival+.4]
    fig,axes=plt.subplots(3,1,figsize=(12,8),sharex=True,layout='constrained')
    for ax,key,unit in zip(axes,('output','measurement','requested_input'),('Output difference / m','Available sensor difference / m','Control request difference / N')):
        ax.plot([x[i]['time_s'] for i in mask],[x[i][key]-y[i][key] for i in mask],lw=2,c=COLORS[1]);ax.axvspan(start,arrival,alpha=.15,color='#c28a3d');ax.axvline(arrival,c='#c85f57',ls='--');ax.set_ylabel(unit)
    axes[-1].set_xlabel('Time / s');fig.suptitle('Before changed measurement arrival, all 160 pulse/no-pulse pairs have identical controls\nExample: '+c['case_id']+' | shaded: pulse begins to first possible changed sample');save(fig,'causal-information')
    def rawlinks(c):
        cid=c['case_id'];original_url='../compensation-followup-2026-11-02/pid_dob_followup/validation/'+original[cid]['trace_file']
        links=f'<a href="{original_url}">原始</a>'
        for t in TREATMENTS[1:]:links+=f' · <a href="counterfactuals/{diag[cid,t]["trace_file"]}">{t}</a>'
        return links
    rows=''.join(f'<tr><td>{c["case_id"]}</td><td>{"退步" if c["regressed"] else "超标" if c["unmet"] else "达标"}</td><td>{c["nrmse"]:.5f}</td><td>{rawlinks(c)}</td></tr>' for c in sorted(cases,key=lambda c:(not c['unmet'],-c['nrmse'])))
    images=''.join(f'<figure><a href="figures/{name}.svg"><img src="figures/{name}.png" alt="{name}"></a><figcaption>{name} · 点击打开SVG</figcaption></figure>' for name in figures)
    (OUT/'report.html').write_text(f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>53项剩余误差定位</title>
<style>body{{font:17px/1.8 "Microsoft YaHei",sans-serif;background:#11151b;color:#e1e7ee;max-width:1400px;margin:24px auto;padding:0 24px}}a{{color:#7ac9df}}img{{width:100%}}figure{{margin:30px 0}}td,th{{padding:8px;border-bottom:1px solid #46515a}}table{{width:100%}}h1,h2{{color:white}}</style>
<h1>53项剩余误差与2项退步：800次配对诊断</h1>
<p>计数按原160个配对位置保留。移除脉冲后只有132个不同物理输入：8个超标边界位置对应同一个输入（质量1.8kg、延迟0.3s，NRMSE约0.259987）。移除延迟后有144个不同输入，22个不同超标输入对应29个配对位置。重复位置不作为独立实验。<a href="input-distinctness.json">去重核对</a></p>
<p>当前冻结控制器参数未改变。160个上轮验证输入在本轮作为已观察开发数据。仅关闭噪声：超标53→52；移除脉冲：53→8（域内35→0），修复原53中的46项，另有1个原先达标输入超标；移除延迟：53→29；匹配观测名义质量：53→31。最后一项使用真实模型信息，仅为离线诊断。</p>
<p>原53项的误差能量约40.4%在脉冲前、37.3%在脉冲中、22.3%在脉冲后。时间分区不是可加的因果归因；参考瞬态本身仍占用误差预算。噪声不是剩余误差的主要来源，但明显增加动作变化率。大质量与长延迟组合的21个已观察输入中15项超标，属于本样本的关联描述。</p>
<p>同噪声脉冲/无脉冲配对在新测量到达之前的控制请求全部相同（160项，共37356拍）。预测器能补偿已知历史，不能提前知道未宣布的扰动。全部输入的静态维持量落在±5N以内，最小余量1N；静态可达不代表瞬态全部达标。</p>
<p><a href="analysis.json">完整分析</a> · <a href="case-diagnosis.csv">逐工况诊断CSV</a> · <a href="protocol.md">预声明协议</a> · <a href="independent-audit.json">800次独立重放</a> · <a href="design-audit.json">配对设计核对</a> · <a href="../../docs/OBSERVER_RESIDUAL_RESULTS.md">结论与后续方向</a></p>
{images}<h2>全部160项的原始轨迹与五种配对处理</h2><table><tr><th>工况</th><th>原状态</th><th>原NRMSE</th><th>原始CSV</th></tr>{rows}</table></html>''',encoding='utf-8')
    (OUT/'figures.json').write_text(json.dumps(dict(figure_pairs=len(figures),names=figures),indent=2),encoding='utf-8')
    print(json.dumps(dict(figure_pairs=len(figures),report=str(OUT/'report.html'))))
if __name__=='__main__':main()
