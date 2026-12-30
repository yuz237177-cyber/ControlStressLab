"""Preserve both declared joint studies, fresh checks and remaining regressions."""
import csv,html,json,shutil
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parents[1]
INITIAL=ROOT/'outputs/pid-observer-joint-2026-11-02';FOLLOW=ROOT/'outputs/pid-observer-reference-2026-11-02'
OUT=ROOT/'outputs/pid-observer-joint-review'
COLORS=('#647b92','#188675','#bd8551','#a77bc1','#468ec0')
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
def trace(stage,r):
    with (stage/r['trace_file']).open(encoding='utf-8') as f:
        return [{k:float(v) if v else np.nan for k,v in row.items() if k not in ('action_taken','transition_completed')} for row in csv.DictReader(f)]
def summarize(rs):return dict(n=len(rs),unmet=sum(bool(r['issues']) for r in rs),mean_nrmse=float(np.mean([r['metrics']['normalized_rmse'] for r in rs])),worst_nrmse=max(r['metrics']['normalized_rmse'] for r in rs),mean_action=float(np.mean([r['metrics']['input_variation_rate'] for r in rs])))
def main():
    if OUT.exists():raise FileExistsError(OUT)
    phases=[INITIAL/'joint_observer_pid',FOLLOW/'joint_reference_followup']
    assert all(read(p/'independent-audit.json')['passed'] and read(p.parent/'selection-audit.json')['passed'] for p in phases)
    OUT.mkdir();(OUT/'figures').mkdir();figures=[]
    plt.rcParams.update({'font.size':11,'axes.titleweight':'bold','axes.labelweight':'bold'})
    def save(fig,name):
        for ax in fig.axes:ax.grid(alpha=.15)
        for ext in ('png','svg'):
            p=OUT/f'figures/{name}.{ext}';fig.savefig(p,dpi=170);dst=ROOT/f'docs/design/pid-observer-joint-{name}.{ext}'
            if dst.exists():raise FileExistsError(dst)
            shutil.copyfile(p,dst)
        figures.append(name);plt.close(fig)
    data=[]
    for phase in phases:
        plan=read(phase.parent/'plan.json');dev=read(phase/'development/results.json');decision=read(phase/'decision.json');assessed=read(phase/'development-decision.json')
        frozen=read(phase/'selection.json') if (phase/'selection.json').exists() else None
        best=frozen['candidate'] if frozen else min(assessed['candidates'][1:],key=lambda c:(*c['score'],c['candidate_id']))
        cid=best['candidate_id'];b=summarize([r for r in dev if r['candidate_id']==0]);c=summarize([r for r in dev if r['candidate_id']==cid])
        data.append(dict(phase=phase,plan=plan,records=dev,decision=decision,assessed=assessed,frozen=frozen,best=best,baseline=b,candidate=c))
    fig,axes=plt.subplots(1,2,figsize=(14,5),layout='constrained')
    for i,d in enumerate(data):
        screens=read(d['phase']/'linear-screen.json')['candidates'];counts=[len(screens),sum(s['schur_passed'] for s in screens),sum(s['passed'] for s in screens),len(d['assessed']['short_eligible_ids'])]
        bars=axes[i].bar(['Proposed','Schur','Decay floor','Short eligible'],counts,color=COLORS[:4]);axes[i].bar_label(bars,padding=3);axes[i].margins(y=.12);axes[i].set_title(('Joint PID / observer','Reference-path followup')[i]+'\nFirst three counts include baseline',fontsize=11)
    fig.suptitle('Two separately declared studies; full failed history retained');save(fig,'screening')
    fig,axes=plt.subplots(1,3,figsize=(15,5),layout='constrained')
    for ax,key,title in zip(axes,('unmet','mean_nrmse','worst_nrmse'),('Unmet / 240 observed inputs','Mean NRMSE','Worst NRMSE')):
        values=[data[1]['baseline'][key],data[0]['candidate'][key],data[1]['candidate'][key]];bars=ax.bar(['Baseline','Initial observation','Followup candidate'],values,color=COLORS[:3]);ax.bar_label(bars,fmt='%.0f' if key=='unmet' else '%.4f',padding=3);ax.margins(y=.15);ax.set_title(title);ax.tick_params(axis='x',rotation=12)
    fig.suptitle('Development comparisons; initial observation was not accepted');save(fig,'development')
    d=data[1];fig,axes=plt.subplots(1,2,figsize=(14,5),layout='constrained')
    for index,anchor in enumerate((0,4,8,12,70)):
        candidates=[c for c in d['plan']['phases'][0]['candidates'] if c['anchor_id']==anchor];candidates.sort(key=lambda c:c['parameters']['derivative_reference_weight'])
        x=[c['parameters']['derivative_reference_weight'] for c in candidates]
        stats=[summarize([r for r in d['records'] if r['candidate_id']==c['candidate_id']]) for c in candidates]
        for ax,key in zip(axes,('unmet','mean_nrmse')):ax.plot(x,[v[key] for v in stats],'o-',c=COLORS[index],label=f'Feedback anchor {anchor}')
    axes[0].set(xlabel='Reference D weight',ylabel='Unmet / 240',title='Same feedback, different reference path');axes[1].set(xlabel='Reference D weight',ylabel='Mean NRMSE',title='Saturation can couple reference and later response');axes[0].legend(fontsize=9);save(fig,'reference-weights')
    fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained')
    for index,phase_data in enumerate(data):
        rs=phase_data['records'];ids=sorted({r['candidate_id'] for r in rs})
        for cid in ids:
            rows=[r for r in rs if r['candidate_id']==cid];v=summarize(rows);axes[index].scatter(v['mean_nrmse'],v['mean_action'],s=100 if cid==phase_data['best']['candidate_id'] else 25,c=COLORS[1] if cid==phase_data['best']['candidate_id'] else COLORS[0],alpha=.8);axes[index].annotate(str(cid),(v['mean_nrmse'],v['mean_action']),fontsize=8)
        axes[index].set(xlabel='Mean NRMSE',ylabel='Mean action variation / s',title=('Initial joint study','Reference-path followup')[index])
    save(fig,'error-action')
    def overlay(stage,before,after,name,title):
        fig,axes=plt.subplots(3,1,figsize=(12,9),sharex=True,layout='constrained')
        for i,r in enumerate((before,after)):
            rows=trace(stage,r);times=[x['time_s'] for x in rows]
            axes[0].plot(times,[x['output'] for x in rows],c=COLORS[i],lw=1.8,label=('Current baseline','New candidate')[i]);axes[1].plot(times,[x['reference']-x['output'] for x in rows],c=COLORS[i]);axes[2].plot(times,[x['applied_input'] for x in rows],c=COLORS[i])
        axes[0].plot(times,[x['reference'] for x in rows],'--',c='#aaa',label='Reference');axes[0].legend();axes[0].set_ylabel('Output / m');axes[1].set_ylabel('Error / m');axes[2].set(ylabel='Applied input / N',xlabel='Time / s');fig.suptitle(title);save(fig,name)
    devbase={r['stimulus_sha256']:r for r in d['records'] if r['candidate_id']==0};selected=[r for r in d['records'] if r['candidate_id']==d['best']['candidate_id']]
    worst=max(selected,key=lambda r:r['metrics']['normalized_rmse']);overlay(d['phase']/'development',devbase[worst['stimulus_sha256']],worst,'development-worst','Worst observed development error | '+worst['case_id'])
    fresh_groups=None;recovery=None;regressed=[];fresh=[]
    if (d['phase']/'validation').exists():
        fresh=read(d['phase']/'validation/results.json');fresh_groups=read(d['phase']/'validation-summary.json')['groups'];before={r['stimulus_sha256']:r for r in fresh if r['candidate_id']==0};after=[r for r in fresh if r['candidate_id']==1]
        regressed=[r for r in after if r['issues'] and not before[r['stimulus_sha256']]['issues']]
        fig,axes=plt.subplots(1,3,figsize=(15,5),layout='constrained');x=np.arange(2)
        for ax,metric,title in zip(axes,('count','normalized_rmse','input_variation_rate'),('Error violations','Mean NRMSE','Mean action variation / s')):
            for i,role in enumerate(('baseline','improved')):
                values=[fresh_groups[f][role]['violations']['error_max'] if metric=='count' else fresh_groups[f][role]['mean'][metric] for f in ('fresh_domain','boundary')]
                bars=ax.bar(x+(i-.5)*.34,values,.34,color=COLORS[i],label=('Baseline','Frozen candidate')[i]);ax.bar_label(bars,fmt='%.0f' if metric=='count' else '%.3f',padding=3)
            ax.set_xticks(x,['New domain / 128','New boundary / 32']);ax.set_title(title);ax.margins(y=.16)
        axes[0].legend(fontsize=9);fig.suptitle('Identical fresh inputs, parameters frozen before measurement');save(fig,'fresh-overview')
        fig,ax=plt.subplots(figsize=(7,6),layout='constrained');ax.scatter([before[r['stimulus_sha256']]['metrics']['normalized_rmse'] for r in after],[r['metrics']['normalized_rmse'] for r in after],s=25,alpha=.6,c=COLORS[1]);limit=max(r['metrics']['normalized_rmse'] for r in fresh);ax.plot([0,limit],[0,limit],'--',c='#aaa');ax.axhline(.25,c='#c85f57',ls=':');ax.axvline(.25,c='#c85f57',ls=':');ax.set(xlabel='Baseline NRMSE',ylabel='Frozen candidate NRMSE',title=f'All 160 fresh pairs; regressed inputs: {len(regressed)}');save(fig,'fresh-pairs')
        for i,r in enumerate(regressed[:4],1):overlay(d['phase']/'validation',before[r['stimulus_sha256']],r,f'fresh-regression-{i}','Retained fresh regression | '+r['case_id'])
        worst=max(after,key=lambda r:r['metrics']['normalized_rmse']);overlay(d['phase']/'validation',before[worst['stimulus_sha256']],worst,'fresh-worst','Worst remaining fresh error | '+worst['case_id'])
    if (d['phase']/'recovery-development-summary.json').exists():
        stage='recovery-final' if (d['phase']/'recovery-final-summary.json').exists() else 'recovery-development';values=read(d['phase']/(stage+'-summary.json'))['cases'];cid=1 if stage=='recovery-final' else d['best']['candidate_id']
        fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained')
        for i,c in enumerate((0,cid)):
            rows=[r for r in values if r['candidate_id']==c];times=[r['recovery_after_release_s'] if r['recovery_after_release_s'] is not None else np.nan for r in rows];axes[0].plot(range(len(rows)),times,'o-',c=COLORS[i],label=('Baseline','Candidate')[i]);axes[1].semilogy(range(len(rows)),[max(r['final_10s_max_abs_error'],1e-16) for r in rows],'o-',c=COLORS[i])
        axes[0].set(xlabel='Recovery case',ylabel='Final entry after release / s',title='All 12 recovery cases retained');axes[0].legend();axes[1].axhline(.01,c='#c85f57',ls=':');axes[1].set(xlabel='Recovery case',ylabel='Final 10 s max error',title='120 s observed regression');save(fig,'long-recovery');recovery=values
    total=sum(read(p/'independent-audit.json')['total_runs'] for p in phases)
    phase_summaries=[dict(root=str(x['phase'].relative_to(ROOT)),baseline=x['baseline'],development_candidate=x['candidate'],candidate=x['best'],outcome=x['decision']) for x in data]
    summary=dict(new_research_runs=total,approved=d['decision']['approved'],phases=phase_summaries,fresh_groups=fresh_groups,recovery=recovery,
                 fresh_regressions=[dict(case_id=r['case_id'],point=r['point'],trace=r['trace_file']) for r in regressed],figure_pairs=len(figures),figures=figures,
                 scope='Synthetic simulation, fixed known sensor age, finite grid, no hardware or continuous-domain global proof')
    write(OUT/'summary.json',summary)
    images=''.join(f'<figure><a href="figures/{name}.svg"><img src="figures/{name}.png" alt="{name}"></a></figure>' for name in figures)
    raw=''
    for x in data:
        for stage in ('development','recovery-development','validation','recovery-final','scope-final'):
            if not (x['phase']/stage/'results.json').exists():continue
            root='../'+(x['phase']/stage).relative_to(ROOT/'outputs').as_posix()
            raw+=''.join(f'<tr><td>{stage}</td><td><a href="{root}/{r["trace_file"]}">{r["case_id"]}</a></td><td>{r["metrics"]["normalized_rmse"]:.5f}</td><td>{"超标" if r["issues"] else "达标"}</td></tr>' for r in read(x['phase']/stage/'results.json'))
    (OUT/'report.html').write_text(f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>PID与观测补偿联合验收</title>
<style>body{{font:17px/1.8 "Microsoft YaHei",sans-serif;max-width:1400px;margin:24px auto;padding:0 24px;background:#11151b;color:#e1e7ee}}a{{color:#7ac9df}}img{{width:100%}}figure{{margin:28px 0}}td{{padding:5px;border-bottom:1px solid #43505a}}pre{{white-space:pre-wrap}}</style>
<h1>v1.1 · PID与观测补偿协调</h1><p>先声明96项联合候选，未找到合格替换；保留失败后另声明20项参考通道协调。合计{total}次新增研究仿真，当前最终推荐状态：{str(d['decision']['approved'])}。全部数据与图片保留。</p>
<p>域内/边界分组标签在开发阶段表示历史分组；只有冻结后新种子的配对检查属于本轮未参与选择的验证。控制器只使用延迟测量、声明的固定年龄、固定名义模型和实际输入历史。</p>
<p>长时恢复阶段保留原NRMSE等原始指标，其正式门槛是完成、最终进入误差带、最后10s误差和两类最坏恢复时间；范围回归按声明的尾部误差检查。不能把这些阶段的原始指标标记直接当作短时开发任务的替换结论。</p>
<p><a href="summary.json">完整汇总</a> · <a href="../../docs/PID_OBSERVER_JOINT_RESULTS.md">参数、结果与限制</a> · <a href="../pid-observer-reference-2026-11-02/selection-audit.json">独立选择与冻结核对</a></p><pre>{html.escape(json.dumps(fresh_groups or d['decision'],ensure_ascii=False,indent=2))}</pre>{images}
<h2>全部研究轨迹</h2><table><tr><th>阶段</th><th>原始CSV</th><th>NRMSE</th><th>要求</th></tr>{raw}</table></html>''',encoding='utf-8')
    print(json.dumps(dict(new_runs=total,approved=d['decision']['approved'],figures=len(figures),fresh=fresh_groups),ensure_ascii=False))
if __name__=='__main__':main()
