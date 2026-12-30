"""Generate a decision report for both the development stop and the frozen outcome."""
from pathlib import Path
from statistics import mean
import os
import json
import csv
from html import escape
from diagnose_preview_release import extract,costs,csv_rows,export,plt,np
from advance_preview_evidence_guard import (ROOT,OUT,OLD,FROZEN,FILE,DEV,read,sha,pool,save,
                                            checked,long_pass,summary,checked_phase)

winner=read(OUT/'shortlist.json')['winner']
title='C'+str(winner)
labels=['C34',title]
palette=['#637689','#007f70']
design=ROOT/'docs/design'
gallery=[]


def link(p):
    return Path(os.path.relpath(p,OUT)).as_posix()


def plot(fig,key):
    paths=[]
    for ext in ['png','svg']:
        path=design/f'preview-repair-08-{key}.{ext}'
        fig.savefig(path,dpi=155,bbox_inches='tight',facecolor='white')
        paths.append(path)
    plt.close(fig)
    gallery.append(paths)


def pct(x):
    return f'{100*x:.6f}%'


def analyze(name):
    ps=read(OUT/(name+'-pairs.json'))
    cases=pool()[0] if name=='development' else read(OUT/'fresh/plan.json')['cases']
    proof=read(OUT/('regression-reuse.json' if name=='development' else 'fresh-reuse.json'))
    rows=[]
    metrics=[[],[]]
    for i,p in enumerate(ps):
        c=cases[i]['config']
        d=c['disturbance']
        e=proof['entries'][i]
        assert e['input_sha256']==p['input_sha256']
        data=dict(index=i,mass=c['plant']['mass_kg'],estimate=e['estimated_mass'],
                  delay=c['conditions']['measurement_delay_s'],seed=c['conditions']['seed'],
                  amplitude=d['amplitude'],start=d['start_s'],width=d['pulse_width_s'],
                  shift_pp=100*(p['nrmse'][1]-p['nrmse'][0]),activated=e['anchor'] is not None,
                  reused=p['reused'],input_sha256=p['input_sha256'])
        for j,path in enumerate(p['traces']):
            r=read((ROOT/path).with_name('result.json'))
            assert r['input_sha256']==p['input_sha256'] and p['nrmse'][j]==r['nrmse']
            metrics[j].append(r)
            data.update({labels[j]+'_'+k:v for k,v in dict(nrmse=r['nrmse'],passed=r['passed'],
                        action=r['input_variation_rate'],clip=r['metrics']['saturation_fraction'],
                        bound=r['bound_occupancy'],residual=r['maximum_projected_gradient'],trace=link(ROOT/path)).items()})
        rows.append(data)
    export(OUT/(name+'-metrics.csv'),rows)
    groups={}
    filters={'合计':lambda r:True,'正向':lambda r:r['amplitude']>0,'无载':lambda r:not r['amplitude'],
             '负向短脉冲':lambda r:r['amplitude']<0 and r['width']<=.8,
             '负向较长脉冲':lambda r:r['amplitude']<0 and r['width']>.8,
             '轻质量端点':lambda r:r['mass']==.5,'重质量端点':lambda r:r['mass']==1.8,
             '早于 6 s 加载':lambda r:r['amplitude'] and r['start']<6,
             '6 s 起加载':lambda r:r['amplitude'] and r['start']>=6}
    if name=='fresh':
        for label,start,end in [('常规',0,172),('边界换噪声',172,268),('移动起点',268,292),('前 292 条',0,292),
                                ('轻质量压力',292,324),('前 324 条',0,324),('重质量压力',324,356)]:
            filters[label]=lambda r,a=start,b=end:a<=r['index']<b
    for label,test in filters.items():
        ii=[i for i,r in enumerate(rows) if test(r)]
        if not ii:continue
        info={lab:summary([metrics[j][i] for i in ii]) for j,lab in enumerate(labels)}
        info.update(improved=sum(rows[i]['shift_pp']<0 for i in ii),regressed=sum(rows[i]['shift_pp']>0 for i in ii),
                    same=sum(rows[i]['shift_pp']==0 for i in ii))
        groups[label]=info
    fig,(a,b)=plt.subplots(1,2,figsize=(11.5,4.6))
    for ax in a,b:ax.grid(axis='y',alpha=.23)
    x=[100*r['nrmse'] for r in metrics[0]]
    y=[100*r['nrmse'] for r in metrics[1]]
    lim=max(x+y+[5])+.15
    a.plot([0,lim],[0,lim],ls=':',c='#8195a0')
    a.axhline(5,c='#be4927',ls='--',lw=1)
    a.axvline(5,c='#be4927',ls='--',lw=1)
    b.axhline(0,c='#8195a0')
    for sign,col,lab in [(0,'#bccad4','持平'),(-1,palette[1],'改善'),(1,'#c34120','退步')]:
        ids=[i for i,r in enumerate(rows) if np.sign(r['shift_pp'])==sign]
        a.scatter([x[i] for i in ids],[y[i] for i in ids],s=16,alpha=.65,c=col,label=lab+' '+str(len(ids)))
        if sign:
            b.scatter([rows[i]['start'] for i in ids],[rows[i]['shift_pp'] for i in ids],s=17,c=col,alpha=.6)
    a.set(xlabel='C34 NRMSE / %',ylabel=title+' NRMSE / %',title=('开发回归' if name=='development' else '冻结后新输入')+' · 相同输入')
    a.legend(loc='upper left',frameon=False)
    b.set(xlabel='配置起点 / s',ylabel='误差变化 / 百分点',title='上升为退步，下降为改善')
    fig.tight_layout()
    plot(fig,name)
    return groups,ps,rows


def detail(ps,i,caption,key):
    p=ps[i]
    a=read((ROOT/p['traces'][0]).with_name('config.json'))
    d=a['disturbance']
    start=d['start_s']
    end=start+d['pulse_width_s']
    lo=max(25,round(50*(start-.45)))
    hi=min(600,round(50*(end+.8)))
    lines=[]
    for j,name in enumerate(p['traces']):
        path=ROOT/name
        r,v=extract(path)
        log=csv_rows(path.with_name('observer.csv'))
        v['quiet_prior']=np.array([float(row.get('guard_prior',.1)) for row in log])
        v['cue_mm']=np.array([float(row.get('guard_boost',0))*1000 for row in log])
        if d['amplitude']:
            segments.append(dict(case=caption,controller=labels[j],nrmse=p['nrmse'][j],**costs(r,v),trace=name))
        for k in range(lo,hi):
            samples.append(dict(case=caption,controller=labels[j],sample=k,**{f:vv[k] for f,vv in v.items()}))
        lines.append(v)
    if key:
        fig,axes=plt.subplots(4,1,figsize=(11.8,8.1),sharex=True)
        for ax,(col,text) in zip(axes,[('error_mm','位置偏差 / mm'),('signed_residual_mm','延迟残差 / mm'),
                                      ('estimated_force_N','估计扰动力 / N'),('applied_N','实控力 / N')]):
            ax.axvspan(start,end,color='#e9f0f4')
            ax.axvline(start+a['conditions']['measurement_delay_s']+.02,c='#b04123',ls=':',lw=1)
            ax.grid(axis='y',alpha=.28)
            for j,v in enumerate(lines):
                ax.plot(v['time_s'][lo:hi],v[col][lo:hi],lw=1.7,c=palette[j],ls='--' if not j else '-',
                        label=labels[j]+'  '+pct(p['nrmse'][j]),drawstyle='steps-post' if col=='applied_N' else 'default')
            ax.set_ylabel(text)
        axes[0].legend(loc='best',ncol=2,fontsize=9)
        axes[0].set_title(caption+f"   ·   {a['plant']['mass_kg']:.2f} kg   ·   {d['amplitude']:.2f} N   ·   种子 {a['conditions']['seed']}",loc='left')
        axes[-1].set_xlabel('时间 / s      灰色为施载区间，竖线为加载后首个可能受影响的测量')
        fig.tight_layout()
        plot(fig,key)


samples=[]
segments=[]


def main():
    decision=read(OUT/'development-check.json')
    valid=decision['passed']
    stages=list(DEV)
    if valid:
        checked()
        stages+=['fresh','challenge','long']
        receipt=read(FROZEN/'validation-receipt.json')
        assert receipt['frozen_selection_sha256']==sha(FILE)
    else:
        assert not FILE.exists() and not (OUT/'fresh').exists()
    observed=read(OLD/'observed-after-validation.json')
    grp,db,raw={},{},{}
    for name in (['development','fresh'] if valid else ['development']):
        grp[name],db[name],raw[name]=analyze(name)
    if valid:
        for stage in ('fresh','long'):
            for value in read(OUT/stage/'plan.json')['input_sha256']:
                assert value not in observed
                observed[value]=title+'/'+stage
        assert len(observed)==5636
    save(OUT/'observed-after-validation.json',observed)
    save(OUT/'grouped-metrics.json',grp)
    replays=[]
    for i in (275,287,274,286,268,280):
        p=ROOT/f'outputs/preview-before-08-c34-{i}'
        b=ROOT/db['development'][1716+i]['traces'][0]
        assert sha(b)==sha(p/'trace.csv')
        assert all(x.items()<=y.items() for x,y in zip(csv_rows(b.with_name('observer.csv')),csv_rows(p/'observer.csv'),strict=True))
        replays.append(dict(number=i,trace=link(p/'trace.csv'),sha256=sha(b)))
        detail(db['development'],1716+i,'第七组 #'+str(i),'old-'+str(i))
    save(OUT/'reproduction.json',replays)
    table=['| 数据 | C34 通过 | 组合通过 | C34 → 组合平均 | C34 → 组合最坏 | 改善 / 持平 / 退步 |',
           '|---|---:|---:|---:|---:|---:|']
    detail_rows=[]
    fail=[]
    loss=[]
    for name,groups in grp.items():
        cohort='开发' if name=='development' else '验收'
        for desc,g in groups.items():
            x,y=g['C34'],g[title]
            table.append(f"| {cohort} · {desc} | {x['passes']}/{x['cases']} | {y['passes']}/{y['cases']} | {pct(x['mean_nrmse'])} → {pct(y['mean_nrmse'])} | {pct(x['worst_nrmse'])} → {pct(y['worst_nrmse'])} | {g['improved']} / {g['same']} / {g['regressed']} |")
        ps=db[name]
        worst=max(range(len(ps)),key=lambda i:ps[i]['nrmse'][1])
        decline=max(range(len(ps)),key=lambda i:raw[name][i]['shift_pp'])
        bad=[i for i,p in enumerate(ps) if not p['passed'][1]]
        for i in dict.fromkeys(bad+[worst,decline]):
            detail(ps,i,cohort+' #'+str(i),name+'-'+str(i))
        for i,p in enumerate(ps):
            rr=raw[name][i]
            if i in bad:fail.append(dict(stage=name,**rr))
            if p['nrmse'][1]>p['nrmse'][0]:loss.append(dict(stage=name,**rr))
            links=[link(ROOT/t) for t in p['traces']]
            detail_rows.append([cohort,i,rr['seed'],rr['mass'],rr['amplitude'],rr['start'],rr['width'],rr['delay'],*p['nrmse'],*links,p['passed'][1],p['reused']])
    export(OUT/'event-samples.csv',samples)
    export(OUT/'event-costs.csv',segments)
    if loss:export(OUT/'regressions.csv',loss)
    if fail:export(OUT/'paired-failures.csv',fail)
    runs=[]
    audits={}
    for stage in stages:
        plan,results=checked_phase(OUT,stage)
        audits[stage]=sha(OUT/stage/'independent-raw-audit.json')
        for r in results:
            i=r['case_index']
            runs.append(dict(stage=stage,index=plan['original_indices'][i] if 'original_indices' in plan else i,
                  cid=r['candidate_id'],nrmse=r['nrmse'],passed=long_pass(r) if stage=='long' else r['passed'],
                  rate=r['input_variation_rate'],clip=r['metrics']['saturation_fraction'],bound=r['bound_occupancy'],
                  max_residual=r['maximum_projected_gradient'],input_sha256=r['input_sha256'],trace=r['trace_file']))
    export(OUT/'all-runs.csv',runs)
    export(OUT/'all-failures.csv',[r for r in runs if not r['passed']])
    last='fresh' if valid else 'development'
    x=grp[last]['合计'][title]
    ok=valid and receipt['finite_study_passed']
    state=('本批有限验收通过' if ok else '逐条目标未达到') if valid else '开发回归未全部通过，按协议停止冻结和新输入验收'
    result=f"{title} 在"+('冻结后短时验收' if valid else '开发回归')+f"中通过 {x['passes']}/{x['cases']}，最坏 NRMSE 为 {pct(x['worst_nrmse'])}。{state}。"
    if valid:
        result+=f"长时恢复通过 {receipt['long_recovery_passes']}/12，末段最大偏差 {1000*receipt['worst_tail_error']:.6f} mm。"
    evidence=f"最大动作变化率 {x['worst_variation']:.6f}/s，最大截断比例 {pct(x['max_clip'])}，最大触界比例 {pct(x['max_occupancy'])}，求解失败 {x['unsuccessful_steps']} 拍，最大残差 {x['max_residual']:.4g}。"
    description='轻质量估计 ≤ 0.8 kg 采用 C45，强负向残差促使内部参考临时上调，并叠加 6 mm 预留。重质量估计 ≥ 1.5 kg 采用 C46，在缺少连续证据时提高无脉冲权重。两者仅在五拍延迟且已决定启用预留时介入。'
    report=['# 第八组 · 预留期间的噪声与加载响应','2026-12-29。**'+result+'**',description,evidence,
            '[协议](PREVIEW_REPAIR_08_PROTOCOL.md) · [离线查询](../outputs/preview-repair-08/report.html) · [筛选](../outputs/preview-repair-08/shortlist.json) · [实跑失败](../outputs/preview-repair-08/all-failures.csv) · [逐拍记录](../outputs/preview-repair-08/event-samples.csv)',
            '## 同输入结果','按未舍入值相对原参考逐条判断。分组有交叉。开发编号为合并索引，新验收单独编号，从 0 开始。','\n'.join(table),
            '## 组合超标清单']
    for r in fail:
        report.append(f"- {r['stage']} #{r['index']}，{r['mass']:.4g} kg、{r['amplitude']:.4g} N、起点 {r['start']:.2f} s、宽 {r['width']:.2f} s、种子 {r['seed']}，[轨迹](../outputs/preview-repair-08/{r[title+'_trace']})，{pct(r[title+'_nrmse'])}。")
    if not fail:report.append('本批组合未发现短时超标。')
    report+=['## 第七组同输入复现','控制器只使用已到达的延迟测量与估计质量。下表数字从同一配置重算，不能将相同编号的不同噪声当作同一次试验。']
    for i in (275,287,274,286,268,280):
        p=db['development'][1716+i]
        report.append(f"- [第七组 #{i}](design/preview-repair-08-old-{i}.png) 从 {pct(p['nrmse'][0])} 到 {pct(p['nrmse'][1])}。")
    if valid:report+=['[冻结记录](../outputs/preview-repair-08/frozen/selection.json) · [验收回执](../outputs/preview-repair-08/frozen/validation-receipt.json)']
    report+=[f"共 {len(runs)} 次实跑经过独立复算。重跑和分支恒等复用分别记录，开发重跑 568 条，另 1,472 条验证恒等性。已见输入 {len(observed)} 条。只覆盖有限合成仿真，尚无全域稳定性证明或硬件验证。桌面默认值不变。"]
    (ROOT/'docs/PREVIEW_REPAIR_08_RESULTS.md').write_text('\n\n'.join(report)+'\n',encoding='utf8')
    html=(ROOT/'scripts/preview_guard_report.html').read_text('utf8')
    for k,v in dict(RESULT=result,DESCRIPTION=description,EVIDENCE=evidence,TITLE=title,DATA=json.dumps(detail_rows,ensure_ascii=False),
        CHARTS=''.join(f'<figure><a href="{link(svg)}"><img src="{link(png)}" alt="{png.stem}"></a></figure>' for png,svg in gallery)).items():
        html=html.replace('@@'+k+'@@',v)
    (OUT/'report.html').write_text(html,encoding='utf8')
    files=list(OUT.glob('*.csv'))+list(OUT.glob('*.json'))+[OUT/'report.html',ROOT/'docs/PREVIEW_REPAIR_08_RESULTS.md']+[p for g in gallery for p in g]
    target=OUT/'delivery-checks.json'
    save(target,dict(checks_passed=True,performance_passed=ok,development_passed=valid,runs=len(runs),audit_sha256=audits,
                 distinct_short=len(detail_rows),observed_after=len(observed),paired_failures=len(fail),chart_pairs=len(gallery),
                 files={link(f):sha(f) for f in files if f!=target}))
    print(result,evidence,flush=True)


if __name__=='__main__':
    main()
