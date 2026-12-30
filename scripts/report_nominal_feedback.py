"""Preserve finite-model tradeoffs and all successful/failed nonlinear candidates."""
import csv,html,json,math,shutil
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'outputs/nominal-feedback-2026-11-03';PHASE=OUT/'nominal_feedback'
DIAG=ROOT/'outputs/nominal-model-diagnosis-2026-11-03';COLORS=('#647b92','#168775','#c0774d','#9a77b5')
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
def summarize(rs):
    return dict(n=len(rs),unmet=sum(bool(r['issues']) for r in rs),mean_nrmse=float(np.mean([r['metrics']['normalized_rmse'] for r in rs])),
        worst_nrmse=max(r['metrics']['normalized_rmse'] for r in rs),mean_action=float(np.mean([r['metrics']['input_variation_rate'] for r in rs])),mean_saturation=float(np.mean([r['metrics']['saturation_fraction'] for r in rs])))
def trace(stage,r):
    with (stage/r['trace_file']).open(encoding='utf-8') as f:return [{k:float(v) if v else np.nan for k,v in row.items() if k not in ('action_taken','transition_completed')} for row in csv.DictReader(f)]

def main():
    if (OUT/'figures').exists():raise FileExistsError(OUT/'figures')
    assert read(DIAG/'independent-audit.json')['passed'] and read(OUT/'selection-audit.json')['passed'] and read(PHASE/'independent-audit.json')['passed']
    (OUT/'figures').mkdir();figures=[];plt.rcParams.update({'font.size':11,'axes.titleweight':'bold','axes.labelweight':'bold'})
    plan=read(OUT/'plan.json');candidates=plan['phases'][0]['candidates'];screens=read(PHASE/'linear-screen.json')['candidates'];records=read(PHASE/'development/results.json')
    assessed=read(PHASE/'development-decision.json');decision=read(PHASE/'decision.json');selection=read(PHASE/'selection.json') if (PHASE/'selection.json').exists() else None
    best=selection['candidate'] if selection else min(assessed['candidates'][1:],key=lambda c:(*c['score'],c['candidate_id']));cid=best['candidate_id']
    ids=list(dict.fromkeys(r['candidate_id'] for r in records));stats={i:summarize([r for r in records if r['candidate_id']==i]) for i in ids}
    def save(fig,name):
        for ax in fig.axes:ax.grid(alpha=.15)
        for ext in ('png','svg'):
            path=OUT/f'figures/{name}.{ext}';fig.savefig(path,dpi=170);target=ROOT/f'docs/design/nominal-feedback-{name}.{ext}'
            if target.exists():raise FileExistsError(target)
            shutil.copyfile(path,target)
        figures.append(name);plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained');diag=read(DIAG/'summary.json')['rows']
    for i,structure in enumerate(('current_dob','filtered_candidate_5')):
        rows=[r for r in diag if r['structure']==structure];axes[0].plot([r['nominal_mass'] for r in rows],[r['worst_spectral_radius'] for r in rows],'o-',c=COLORS[i],label=structure)
    axes[0].axhline(1,c=COLORS[2],ls='--');axes[0].set(xlabel='Fixed nominal mass / kg',ylabel='Worst radius on 9 diagnostic points',title='A larger nominal mass is not uniformly safer');axes[0].legend(fontsize=9)
    counts=[len(candidates),sum(s['schur_passed'] for s in screens),sum(s['passed'] for s in screens),len(ids),len(assessed['short_eligible_ids'])]
    bars=axes[1].bar(['Proposed','Schur','Decay floor','Simulated','Short eligible'],counts,color=[*COLORS,COLORS[1]]);axes[1].bar_label(bars,padding=3);axes[1].margins(y=.15);axes[1].tick_params(axis='x',rotation=15);axes[1].set_title('Finite candidate screening\nFirst four counts include baseline',fontsize=11);save(fig,'diagnosis-screen')
    entries=read(DIAG/'models.json')['entries'];nominals=(.25,.35,.5,.65,.8,1.,1.3,1.8);physical=[(m,d) for m in (.5,1.15,1.8) for d in (0.,.16,.3)]
    fig,axes=plt.subplots(1,2,figsize=(13,6),layout='constrained')
    for i,structure in enumerate(('current_dob','filtered_candidate_5')):
        grid=np.array([[next(e['spectral_radius'] for e in entries if e['structure']==structure and e['nominal_mass']==n and e['mass_kg']==m and e['delay_s']==d) for n in nominals] for m,d in physical])
        img=axes[i].imshow(grid,vmin=.97,vmax=1.03,cmap='RdYlBu_r',aspect='auto');axes[i].set_xticks(range(8),[str(n) for n in nominals]);axes[i].set_yticks(range(9),[f'm={m}, delay={d}' for m,d in physical]);axes[i].set(xlabel='Fixed nominal mass / kg',title=structure)
        for y,x in np.argwhere(grid>=1):axes[i].text(x,y,'x',ha='center',va='center',fontweight='bold')
    fig.colorbar(img,ax=axes,label='Spectral radius (x marks non-Schur)');save(fig,'mismatch-map')
    fig,axes=plt.subplots(1,3,figsize=(15,5),layout='constrained')
    for ax,key,title in zip(axes,('unmet','mean_nrmse','worst_nrmse'),('Unmet / 400 observed inputs','Mean NRMSE','Worst NRMSE')):
        bars=ax.bar(range(len(ids)),[stats[i][key] for i in ids],color=[COLORS[1] if i==cid else COLORS[0] for i in ids]);ax.bar_label(bars,fmt='%.0f' if key=='unmet' else '%.3f',fontsize=8,rotation=60,padding=2);ax.set_xticks(range(len(ids)),[str(i) for i in ids]);ax.set(xlabel='Candidate ID',title=title);ax.margins(y=.2)
    fig.suptitle('Development only; highlighted observation is not automatically accepted');save(fig,'development-all')
    fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained')
    for i in ids:
        for ax,key,label in zip(axes,('mean_action','mean_saturation'),('Mean action variation / s','Mean saturation fraction')):
            ax.scatter(stats[i]['mean_nrmse'],stats[i][key],s=80 if i in (0,cid) else 30,c=COLORS[1] if i==cid else COLORS[0]);ax.annotate(str(i),(stats[i]['mean_nrmse'],stats[i][key]),fontsize=8);ax.set(xlabel='Mean NRMSE',ylabel=label)
    save(fig,'error-action')
    baseline=candidates[0]['parameters'];anchors=[i for i in ids if all(v==baseline[k] for k,v in candidates[i]['parameters'].items() if k!='nominal_mass')];anchors.sort(key=lambda i:candidates[i]['parameters']['nominal_mass'])
    fig,axes=plt.subplots(1,3,figsize=(15,5),layout='constrained')
    for ax,key,title in zip(axes,('mean_nrmse','unmet','decay'),('Mean NRMSE / observed inputs','Unmet / 400','Finite minimum decay / s')):
        ax.plot([candidates[i]['parameters']['nominal_mass'] for i in anchors],[screens[i]['worst_decay_rate_per_s'] if key=='decay' else stats[i][key] for i in anchors],'o-',c=COLORS[1]);ax.set(xlabel='Fixed nominal mass / kg',title=title)
    save(fig,'nominal-only')
    def overlay(stage,before,after,name,title):
        fig,axes=plt.subplots(3,1,figsize=(12,9),sharex=True,layout='constrained')
        for i,r in enumerate((before,after)):
            rows=trace(stage,r);times=[v['time_s'] for v in rows];axes[0].plot(times,[v['output'] for v in rows],c=COLORS[i],lw=1.8,label=('Current baseline','Candidate observation')[i]);axes[1].plot(times,[v['reference']-v['output'] for v in rows],c=COLORS[i]);axes[2].plot(times,[v['applied_input'] for v in rows],c=COLORS[i])
        axes[0].plot(times,[v['reference'] for v in rows],'--',c='#aaa');axes[0].legend();axes[0].set_ylabel('Output / m');axes[1].set_ylabel('Error / m');axes[2].set(xlabel='Time / s',ylabel='Applied input / N');fig.suptitle(title);save(fig,name)
    before={r['stimulus_sha256']:r for r in records if r['candidate_id']==0};after=[r for r in records if r['candidate_id']==cid]
    paired=[(before[r['stimulus_sha256']],r) for r in after]
    worst=max(paired,key=lambda pair:pair[1]['metrics']['normalized_rmse']);overlay(PHASE/'development',*worst,'development-worst','Worst candidate development error | '+worst[1]['case_id'])
    gain=max(paired,key=lambda pair:pair[0]['metrics']['normalized_rmse']-pair[1]['metrics']['normalized_rmse']);overlay(PHASE/'development',*gain,'development-largest-gain','Largest observed development reduction | '+gain[1]['case_id'])
    loss=max(paired,key=lambda pair:pair[1]['metrics']['normalized_rmse']-pair[0]['metrics']['normalized_rmse']);overlay(PHASE/'development',*loss,'development-largest-loss','Largest observed development regression | '+loss[1]['case_id'])
    models=read(PHASE/'linear-models.json')['entries'];fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained');grids=[]
    for index,id_ in enumerate((0,cid)):
        selected=[e for e in models if e['candidate_id']==id_];grid=np.array([[-math.log(max(abs(np.linalg.eigvals(np.array(next(e['model']['closed']['A'] for e in selected if e['mass_kg']==m and abs(e['delay_s']-d*.02)<1e-10))))))/.02 for d in range(16)] for m in (.5,.825,1.15,1.475,1.8)])
        grids.append(grid)
    common_max=max(float(np.max(g)) for g in grids)
    for index,(id_,grid) in enumerate(zip((0,cid),grids)):
        img=axes[index].imshow(grid,aspect='auto',cmap='viridis',vmin=0,vmax=common_max);axes[index].set_xticks((0,5,10,15),('0','.10','.20','.30'));axes[index].set_yticks(range(5),('.5','.825','1.15','1.475','1.8'));axes[index].set(xlabel='Sensor delay / s',ylabel='Physical mass / kg',title=f'Complete internal decay, candidate {id_}');fig.colorbar(img,ax=axes[index],label='Decay / s')
    save(fig,'decay-grid')
    fresh_groups=None;regressions=[];metric_regressions=[]
    if (PHASE/'validation/results.json').exists():
        fresh=read(PHASE/'validation/results.json');fresh_groups=read(PHASE/'validation-summary.json')['groups'];b={r['stimulus_sha256']:r for r in fresh if r['candidate_id']==0};a=[r for r in fresh if r['candidate_id']==1];regressions=[r for r in a if r['issues'] and not b[r['stimulus_sha256']]['issues']]
        metric_regressions=[dict(case_id=r['case_id'],baseline_nrmse=b[r['stimulus_sha256']]['metrics']['normalized_rmse'],candidate_nrmse=r['metrics']['normalized_rmse'],point=r['point']) for r in a if r['metrics']['normalized_rmse']>b[r['stimulus_sha256']]['metrics']['normalized_rmse']]
        fig,axes=plt.subplots(1,3,figsize=(15,5),layout='constrained');x=np.arange(2)
        for ax,key,title in zip(axes,('violations','normalized_rmse','input_variation_rate'),('Error violations','Mean NRMSE','Mean action variation / s')):
            for i,role in enumerate(('baseline','improved')):
                vals=[fresh_groups[f][role]['violations']['error_max'] if key=='violations' else fresh_groups[f][role]['mean'][key] for f in ('fresh_domain','boundary')];bars=ax.bar(x+(i-.5)*.34,vals,.34,color=COLORS[i],label=role);ax.bar_label(bars,fmt='%.0f' if key=='violations' else '%.3f',padding=3)
            ax.set_xticks(x,['New domain / 128','New boundary / 32']);ax.set_title(title);ax.margins(y=.2)
        axes[0].legend();save(fig,'fresh-overview')
        fig,ax=plt.subplots(figsize=(7,6),layout='constrained');ax.scatter([b[r['stimulus_sha256']]['metrics']['normalized_rmse'] for r in a],[r['metrics']['normalized_rmse'] for r in a],c=COLORS[1],s=25,alpha=.6);limit=max(r['metrics']['normalized_rmse'] for r in fresh);ax.plot([0,limit],[0,limit],'--',c='#aaa');ax.axhline(.25,c=COLORS[2],ls=':');ax.axvline(.25,c=COLORS[2],ls=':');ax.set(xlabel='Current baseline NRMSE',ylabel='Frozen candidate NRMSE',title='All 160 fresh input pairs');save(fig,'fresh-pairs')
        worst=max(a,key=lambda r:r['metrics']['normalized_rmse']);overlay(PHASE/'validation',b[worst['stimulus_sha256']],worst,'fresh-worst','Worst remaining fresh error | '+worst['case_id'])
        gain=max(a,key=lambda r:b[r['stimulus_sha256']]['metrics']['normalized_rmse']-r['metrics']['normalized_rmse']);overlay(PHASE/'validation',b[gain['stimulus_sha256']],gain,'fresh-largest-gain','Largest fresh reduction | '+gain['case_id'])
        loss=max(a,key=lambda r:r['metrics']['normalized_rmse']-b[r['stimulus_sha256']]['metrics']['normalized_rmse']);overlay(PHASE/'validation',b[loss['stimulus_sha256']],loss,'fresh-largest-loss','Largest fresh NRMSE increase (even if still feasible) | '+loss['case_id'])
        for i,r in enumerate(regressions[:3],1):overlay(PHASE/'validation',b[r['stimulus_sha256']],r,f'fresh-regression-{i}','Retained frozen-candidate regression | '+r['case_id'])
    recovery=None
    if (PHASE/'recovery-development-summary.json').exists():
        stage='recovery-final' if (PHASE/'recovery-final-summary.json').exists() else 'recovery-development';recovery=read(PHASE/(stage+'-summary.json'))['cases'];candidate_id=1 if stage=='recovery-final' else cid
        fig,axes=plt.subplots(1,2,figsize=(13,5),layout='constrained')
        for i,id_ in enumerate((0,candidate_id)):
            rows=[r for r in recovery if r['candidate_id']==id_];axes[0].plot(range(len(rows)),[r['recovery_after_release_s'] if r['recovery_after_release_s'] is not None else np.nan for r in rows],'o-',c=COLORS[i],label=('Baseline','Candidate')[i]);axes[1].semilogy(range(len(rows)),[max(r['final_10s_max_abs_error'],1e-16) for r in rows],'o-',c=COLORS[i])
        axes[0].set(xlabel='Recovery case',ylabel='Final entry after release / s',title='All 12 initial/pulse recovery cases');axes[0].legend();axes[1].axhline(.01,c=COLORS[2],ls='--');axes[1].set(xlabel='Recovery case',ylabel='Final 10 s maximum error',title='120 s recovery check');save(fig,'long-recovery')
    total=read(PHASE/'independent-audit.json')['total_runs'];intervals=sum(round(r['scenario']['duration_s']/r['scenario']['dt_s']) for stage in PHASE.iterdir() if stage.is_dir() and (stage/'results.json').exists() for r in read(stage/'results.json'))
    summary=dict(new_closed_loop_runs=total,intervals=intervals,diagnostic_matrices=144,screen_points=sum(len(s['points']) for s in screens),proposed=90,
        schur_candidates=sum(s['schur_passed'] for s in screens),decay_accepted=sum(s['passed'] for s in screens),simulated_ids=ids,short_eligible_ids=assessed['short_eligible_ids'],
        development_observation_id=cid,development_summary={str(i):stats[i] for i in ids},observation_parameters=best['parameters'],baseline_parameters=baseline,
        baseline_decay=screens[0]['worst_decay_rate_per_s'],observation_decay=screens[cid]['worst_decay_rate_per_s'],decision=decision,fresh_groups=fresh_groups,recovery=recovery,
        development_repaired=sum(bool(b['issues']) and not a['issues'] for b,a in paired),development_regressed=sum(not b['issues'] and bool(a['issues']) for b,a in paired),
        fresh_regressions=[r['case_id'] for r in regressions],fresh_metric_regressions=metric_regressions,figure_pairs=len(figures),figures=figures,product_algorithm_changed=False,full_tests_rerun=False)
    assert total<=plan['max_new_runs'] and intervals<=plan['max_intervals'];write(OUT/'summary.json',summary)
    images=''.join(f'<figure><a href="figures/{name}.svg"><img src="figures/{name}.png" alt="{name}"></a></figure>' for name in figures);raw=''
    for stage in PHASE.iterdir():
        if stage.is_dir() and (stage/'results.json').exists():raw+=''.join(f'<tr><td>{stage.name}</td><td><a href="nominal_feedback/{stage.name}/{r["trace_file"]}">{r["case_id"]}</a></td><td>{r["metrics"]["normalized_rmse"]:.5f}</td></tr>' for r in read(stage/'results.json'))
    (OUT/'report.html').write_text(f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>固定名义模型与反馈协调</title><style>body{{font:17px/1.8 "Microsoft YaHei",sans-serif;background:#11151b;color:#e1e7ee;max-width:1400px;margin:24px auto;padding:0 24px}}a{{color:#7ac9df}}img{{width:100%}}figure{{margin:28px 0}}td{{padding:5px;border-bottom:1px solid #46515a}}pre{{white-space:pre-wrap}}</style><h1>v1.1 · 固定名义模型与反馈协调</h1>
<p>144个离线诊断矩阵之后，另立90项候选协议。本轮实际执行{total}次闭环、{intervals}个区间。当前决定：{html.escape(decision.get('outcome','independent_promotion_pending'))}；未通过阶段保留，不将开发观察当作冻结后新输入结论。</p>
<p>所有候选使用固定名义模型，控制器没有读取真实质量。有限模型和合成仿真不构成连续域或硬件证书。未改产品算法，未重复运行旧272项全量测试。</p><p><a href="summary.json">汇总</a> · <a href="protocol.md">冻结协议</a> · <a href="selection-audit.json">独立筛选审计</a> · <a href="nominal_feedback/independent-audit.json">原始轨迹审计</a> · <a href="../../docs/NOMINAL_FEEDBACK_RESULTS.md">完整结果</a></p><pre>{html.escape(json.dumps(decision,ensure_ascii=False,indent=2))}</pre>{images}<h2>全部原始轨迹</h2><table>{raw}</table></html>''',encoding='utf-8')
    print(json.dumps(dict(runs=total,observation_id=cid,baseline=stats[0],observation=stats[cid],fresh=fresh_groups,decision=decision,figures=len(figures)),ensure_ascii=False))

if __name__=='__main__':main()
