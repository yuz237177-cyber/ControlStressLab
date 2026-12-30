"""Generate the offline paired report from frozen results, including all regressions."""
import json
import os
import statistics
import sys
from pathlib import Path

from diagnose_preview_width_window import (series,summary,curves,plot,axes_style,WIN,LABEL,
                                           BASE,ALT,RED,INK,export,csv_rows,plt,np,DESIGN)
from advance_preview_width_window import OUT,ROOT,FILE,FROZEN,checked,save,read,sha,long_pass,pool,DEV


def local(p):
    return Path(os.path.relpath(p,OUT)).as_posix()


def records(stage):
    if stage=='development':
        cases = pool()[0]
        reuse = read(OUT/'regression-reuse.json')
    else:
        cases = read(OUT/'fresh/plan.json')['cases']
        reuse = read(OUT/'fresh-reuse.json')
    pairs = read(OUT/(stage+'-pairs.json'))
    data=[]
    for i,(case,p,proof) in enumerate(zip(cases,pairs,reuse['entries'])):
        assert i==p['index'] and p['input_sha256']==proof['input_sha256']
        c=case['config']
        d=c['disturbance']
        b,x = [read((ROOT/n).with_name('result.json')) for n in p['traces']]
        assert p['nrmse']==[b['nrmse'],x['nrmse']]
        row=dict(stage=stage,index=i,family=case['family'],mass=c['plant']['mass_kg'],
                 delay=c['conditions']['measurement_delay_s'],seed=c['conditions']['seed'],force=d['amplitude'],
                 start=d['start_s'],width=d['pulse_width_s'],estimated_mass=proof['estimated_mass'],
                 eligible=proof['eligible'],anchor=proof['anchor'],reused=p['reused'],
                 delta_pp=100*(x['nrmse']-b['nrmse']),input_sha256=p['input_sha256'])
        for label,r,trace in zip(['C29',LABEL],[b,x],p['traces']):
            assert r['input_sha256']==p['input_sha256']
            for key,value in dict(nrmse=r['nrmse'],passed=r['passed'],variation=r['input_variation_rate'],
                                  occupancy=r['bound_occupancy'],clip=r['metrics']['saturation_fraction'],
                                  max_residual=r['maximum_projected_gradient'],unsolved=r['solver_unsuccessful_steps'],
                                  trace=local(ROOT/trace)).items():
                row[label+'_'+key]=value
        data.append(row)
    assert len(data)==len(pairs)==len(cases)==reuse['total']
    export(OUT/(stage+'-metrics.csv'),data)
    return data


def summarize(rows):
    def stats(label):
        values=[r[label+'_nrmse'] for r in rows]
        return dict(passes=sum(r[label+'_passed'] for r in rows),mean=statistics.mean(values),
                    worst=max(values),worst_index=rows[values.index(max(values))]['index'],
                    mean_variation=statistics.mean(r[label+'_variation'] for r in rows),
                    max_variation=max(r[label+'_variation'] for r in rows),
                    max_occupancy=max(r[label+'_occupancy'] for r in rows),
                    max_residual=max(r[label+'_max_residual'] for r in rows),
                    max_clip=max(r[label+'_clip'] for r in rows),unsolved=sum(r[label+'_unsolved'] for r in rows))
    return dict(cases=len(rows),improved=sum(r['delta_pp']<0 for r in rows),
                unchanged=sum(r['delta_pp']==0 for r in rows),regressed=sum(r['delta_pp']>0 for r in rows),
                max_rise_pp=max(r['delta_pp'] for r in rows),max_rise_index=max(rows,key=lambda r:r['delta_pp'])['index'],
                C29=stats('C29'),C34=stats(LABEL))


def grouped(rows):
    bins = dict(all=rows,positive=[r for r in rows if r['force']>0],no_load=[r for r in rows if not r['force']],
                heavy=[r for r in rows if r['mass']==1.8],negative=[r for r in rows if r['force']<0],
                negative_short=[r for r in rows if r['force']<0 and r['width']<=.8],
                negative_longer=[r for r in rows if r['force']<0 and r['width']>.8],
                early=[r for r in rows if r['force'] and r['start']<6.],
                late=[r for r in rows if r['force'] and r['start']>=6.],
                triggered=[r for r in rows if r['anchor'] is not None])
    if rows[0]['stage']=='fresh':
        bins.update(ordinary=rows[:172],retest=rows[172:268],nearby=rows[268:292],
                    original=rows[:292],stress=rows[292:])
        for key in ['start','width']:
            for v in sorted({r[key] for r in rows[292:]}):
                bins['stress_'+key+'_'+str(v)]=[r for r in rows[292:] if r[key]==v]
    return {k:summarize(v) for k,v in bins.items() if v}


def selection_plot():
    records=read(OUT/'diagnosis/results.json')
    candidates=range(32,40)
    worst,short,continuous=[],[],[]
    for cid in candidates:
        rows=sorted((r for r in records if r['candidate_id']==cid),key=lambda r:r['case_index'])
        worst.append(100*max(r['nrmse'] for r in rows))
        short.append(100*rows[0]['nrmse'])
        continuous.append(100*rows[1]['nrmse'])
    fig,(a,b)=plt.subplots(1,2,figsize=(12,4.4),gridspec_kw={'width_ratios':[1.8,1]})
    for ax in a,b:
        axes_style(ax)
        ax.axhline(5,c=RED,ls='--',lw=1,label='5% 门槛')
        ax.set_ylabel('NRMSE / %')
    a.set_title('10 条诊断  ·  8 个候选全部通过',loc='left',fontweight='bold')
    x=np.arange(8)
    a.scatter(x,short,c=BASE,s=44,label='第六组 #268')
    a.scatter(x,continuous,c='#c28d35',s=36,label='第六组 #269')
    a.scatter(x,worst,s=98,marker='s',edgecolors=ALT,facecolors='none',linewidth=1.7,label='诊断最坏')
    a.axvline(3.5,c='#c5ced7',lw=1)
    a.set_xticks(x,[f'C{i}\nα={v}' for i,v in zip(candidates,[1,0,-2,-5]*2)],fontsize=9.5)
    a.text(1.5,5.035,'提前 2 个延迟',ha='center',fontsize=9)
    a.text(5.5,5.035,'提前 1 个延迟',ha='center',fontsize=9)
    a.set_ylim(4.4,5.1)
    a.legend(loc='lower center',ncol=4,fontsize=8.4,frameon=False,handletextpad=.45,columnspacing=1.)
    b.set_title('32 条合并筛选  ·  最坏误差',loc='left',fontweight='bold')
    for ix,r in enumerate(read(OUT/'shortlist.json')['combined']):
        value=100*r['worst_nrmse']
        color=ALT if r['passes']==32 else RED
        b.vlines(ix,4.55,value,lw=8,color=color)
        b.text(ix,value+.035,f'{value:.3f}%',ha='center',color=color)
    b.set_xticks(range(3),[f"C{r['candidate_id']}\n{r['passes']}/32" for r in read(OUT/'shortlist.json')['combined']])
    b.set(xlim=(-.6,2.6),ylim=(4.55,5.68))
    fig.tight_layout(w_pad=2)
    plot(fig,'selection')


def weights_plot():
    rows=csv_rows(OUT/'fixed-history-weights.csv')
    fig,axes=plt.subplots(1,2,figsize=(11.8,4.4),sharey=True)
    for ax,i in zip(axes,(268,269)):
        axes_style(ax)
        ax.axvline(7.92,c='#8692a1',ls=':',lw=1.4)
        for alpha,color in [(4,BASE),(-2,ALT),(-5,RED)]:
            rr=[r for r in rows if r['history']==f'C34/#{i}' and float(r['alpha'])==alpha]
            ax.plot([float(r['time_s']) for r in rr],[100*float(r['ended_weight']) for r in rr],
                    label=f'α = {alpha}',lw=2,marker='.',ms=6,color=color)
        ax.set(xlabel='决策时间 / s',ylim=(-3,107))
        ax.set_title(f'第六组 #{i}  ·  '+('7.80 s 已撤载' if i==268 else '持续负载至 9.60 s'),
                     loc='left',fontweight='bold')
        ax.legend(loc='upper left',fontsize=9,frameon=False)
    axes[0].set_ylabel('当前已结束的假设权重 / %')
    fig.text(.06,.01,'固定各自 C34 的测量和执行历史，只更换脉宽系数。竖线标出首个可能体现撤载的测量。权重未经概率校准。',fontsize=9.5)
    fig.tight_layout(rect=(0,.045,1,1))
    plot(fig,'weights')


def delta_plot(rows,key):
    fig,(a,b)=plt.subplots(1,2,figsize=(11.8,4.8),gridspec_kw={'width_ratios':[1.1,1]})
    for ax in a,b:
        axes_style(ax)
    x=[r['C29_nrmse']*100 for r in rows]
    y=[r['C34_nrmse']*100 for r in rows]
    top=max(5.12,max(x),max(y))+.12
    a.plot([1,top],[1,top],c='#909eb2',ls=':',lw=1)
    a.axhline(5,c=RED,ls='--',lw=1)
    a.axvline(5,c=RED,ls='--',lw=1)
    a.set(xlim=(1,top),ylim=(1,top),xlabel='C29 NRMSE / %',ylabel='C34 NRMSE / %')
    a.set_title('同一输入在两种策略下的误差',loc='left',fontweight='bold')
    b.set_title('已触发窗口的输入  ·  按脉宽分列',loc='left',fontweight='bold')
    b.axhline(0,c=INK,lw=.7)
    b.set(xlabel='脉宽 / s',ylabel='C34 − C29 / 百分点',xlim=(.50,2.50))
    for sign,color,name in [(0,'#bbc4cc','持平'),(-1,ALT,'改善'),(1,RED,'退步')]:
        group=[r for r in rows if np.sign(r['delta_pp'])==sign]
        a.scatter([r['C29_nrmse']*100 for r in group],[r['C34_nrmse']*100 for r in group],
                  s=11 if sign==0 else 23,color=color,alpha=.7,label=f'{name} {len(group)}')
        sub=[r for r in group if r['anchor'] is not None]
        b.scatter([r['width'] for r in sub],[r['delta_pp'] for r in sub],s=20,color=color,alpha=.65)
    a.legend(loc='upper left',frameon=False,fontsize=9)
    fig.tight_layout(w_pad=2)
    plot(fig,key)


def stress_plot(fresh):
    fig,axes=plt.subplots(2,2,figsize=(11.7,6.4),sharex=True,sharey=True)
    r=fresh[292:]
    cap=max(5.06,max(a[l+'_nrmse']*100 for a in r for l in ('C29','C34')))+.05
    low=min(a[l+'_nrmse']*100 for a in r for l in ('C29','C34'))-.07
    for ax,start in zip(axes.flat,[2.4,4.8,6.6,7.2]):
        axes_style(ax)
        ax.axhline(5,c=RED,ls='--',lw=1)
        for j,(label,color) in enumerate([('C29',BASE),('C34',ALT)]):
            for seed,mark in [(311301,'o'),(311302,'^')]:
                values=[a[label+'_nrmse']*100 for a in r if a['start']==start and a['seed']==seed]
                places=np.arange(4)+(.1 if j else -.1)
                ax.scatter(places,values,c=color,s=45,marker=mark,alpha=.85,label=f'{label} · {seed}')
        ax.set_xticks(range(4),['0.60','0.62','0.70','2.40'])
        ax.set(xlim=(-.55,3.55),ylim=(low,cap))
        ax.set_title(f'{start:.2f} s 加载',loc='left',fontweight='bold')
    for ax in axes[1]:ax.set_xlabel('脉宽 / s')
    for ax in axes[:,0]:ax.set_ylabel('NRMSE / %')
    fig.legend(*axes[0,0].get_legend_handles_labels(),ncol=4,loc='upper center',frameon=False)
    fig.tight_layout(rect=(0,0,1,.945))
    plot(fig,'stress')


def recovery_plot():
    long=sorted(read(OUT/'long/results.json'),key=lambda r:r['case_index'])
    fig,(a,b)=plt.subplots(1,2,figsize=(11.7,4.4))
    for ax in a,b: axes_style(ax)
    for r in long:
        raw=csv_rows(OUT/r['trace_file'])
        y=np.array([float(v['output']) for v in raw])
        a.plot(np.arange(25,601)*.02,1000*(y[25:601]-.5),lw=1,alpha=.72)
    a.set(xlim=(.5,12),xlabel='时间 / s',ylabel='相对外部阶跃的偏差 / mm')
    a.set_title('12 条长时轨迹的 0.50 至 12 秒',loc='left',fontweight='bold')
    b.bar(range(12),[r['tail_max_error']*1000 for r in long],color=[ALT if long_pass(r) else RED for r in long])
    b.axhline(10,c=RED,ls='--',label='10 mm 门槛',lw=1.2)
    b.set_xticks(range(12))
    b.set(xlabel='长时输入编号',ylabel='最大绝对偏差 / mm',ylim=(0,max(11,1100*max(r['tail_max_error'] for r in long))))
    b.set_title('110 至 120 秒的恢复误差',loc='left',fontweight='bold')
    fig.tight_layout()
    plot(fig,'recovery')


def failures():
    all_rows=[]
    for phase in (*DEV,'fresh','challenge','long'):
        plan=read(OUT/phase/'plan.json')
        for r in sorted(read(OUT/phase/'results.json'),key=lambda r:(r['case_index'],r['candidate_id'])):
            i=r['case_index']
            c=plan['cases'][i]['config']
            all_rows.append(dict(phase=phase,local_index=i,index=plan['original_indices'][i] if 'original_indices' in plan else i,
                candidate_id=r['candidate_id'],input_sha256=r['input_sha256'],seed=c['conditions']['seed'],
                mass=c['plant']['mass_kg'],delay=c['conditions']['measurement_delay_s'],
                force=c['disturbance']['amplitude'],start=c['disturbance']['start_s'],width=c['disturbance']['pulse_width_s'],
                passed=long_pass(r) if phase=='long' else r['passed'],nrmse=r['nrmse'],variation=r['input_variation_rate'],
                occupancy=r['bound_occupancy'],clip=r['metrics']['saturation_fraction'],residual=r['maximum_projected_gradient'],
                unsolved=r['solver_unsuccessful_steps'],tail_error=r['tail_max_error'],trace=r['trace_file']))
    export(OUT/'all-runs.csv',all_rows)
    failed=[r for r in all_rows if not r['passed']]
    export(OUT/'all-failures.csv',failed)
    return failed


def dev_report():
    dev=records('development')
    save(OUT/'development-groups.json',grouped(dev))
    selection_plot()
    weights_plot()
    delta_plot(dev,'development')
    return dev


if __name__=='__main__' and '--dev' in sys.argv:
    checked()
    dev_report()

def history_plot():
    rows=csv_rows(OUT/'history-bound-samples.csv')
    fig,axes=plt.subplots(1,2,figsize=(12,4.6))
    for ax,ids,interval,title in zip(axes,[(274,275),(268,280)],[(7.32,7.62),(7.90,8.18)],
                                    ['重质量  ·  加载识别阶段','轻质量  ·  撤载制动阶段']):
        axes_style(ax)
        ax.axhline(5,ls='--',color=RED,lw=1,label='5% 门槛')
        for i,color in zip(ids,(ALT,INK)):
            group=[r for r in rows if int(r['index'])==i and interval[0]-1e-5<=float(r['time_s'])<=interval[1]+1e-5]
            x=[float(r['time_s']) for r in group]
            y=[100*float(r['lower_nrmse']) for r in group]
            j=next(k for k,v in enumerate(y) if v>5)
            ax.plot(x,y,marker='.',ms=6,lw=2,c=color,label=f'#{i}   {x[j]:.2f} s 首次超线')
            ax.scatter(x[j],y[j],s=90,edgecolors=color,facecolors='white',zorder=6,lw=2)
        ax.set_title(title,loc='left',fontweight='bold')
        ax.set_xlabel('从这一拍开始放宽未来动作 / s')
        ax.set_ylabel('原外部参考 NRMSE 下界 / %')
        ax.legend(loc='lower right',fontsize=9,framealpha=.94,edgecolor='none')
    fig.text(.055,.015,'固定此前动作，未来仅保留 ±5 N。逐个采样点独立计算可达位置区间。下界超过门槛排除该前缀，下界低于门槛不能保证达标。',fontsize=9)
    fig.tight_layout(rect=(0,.05,1,1))
    plot(fig,'history')


def replay_data(dev,fresh):
    def pair(row):
        return [(label,(OUT/row[label+'_trace']).resolve().relative_to(ROOT).as_posix(),color)
                for label,color in [('C29',BASE),('C34',ALT)]]
    for name,title,ids,limits in [
            ('light','轻质量短脉冲  ·  两组新噪声下过冲有所减小，误差仍超过 5%',(268,280),(7.08,8.8)),
            ('stress-pair','新增的压力工况  ·  2.40 s 加载，噪声种子 311301',(293,294),(2.3,4.04))]:
        panels=[(f"第七组 #{i}   ·   脉宽 {fresh[i]['width']:.2f} s   ·   种子 {fresh[i]['seed']}",pair(fresh[i])) for i in ids]
        curves(name,title,panels,limits)
    cases=[(f'第七组 #{i}',fresh[i]) for i in (275,274,268,280,287,286,269,281,293,294,292,295)]
    cases += [(f'第六组 #{i}',dev[1424+i]) for i in (268,269,185)]
    cases += [(f'第五组 #{i}',dev[1132+i]) for i in (280,281)]
    peak=max(fresh,key=lambda r:r['delta_pp'])
    if peak['index'] not in [r['index'] for _,r in cases[:12]]:
        cases.append((f"第七组 #{peak['index']}",peak))
    data,segments,samples=[],[],[]
    for label,row in cases:
        p=pair(row)
        if label=='第六组 #185':
            p.extend([(f'C{i}',f'outputs/preview-repair-07/screen/preview-c{i}-007/trace.csv',RED) for i in (35,39)])
        t0=row['start']
        lo=int(round((t0-.26)*50))
        hi=min(599,round((t0+row['width']+1)*50))
        meta={k:row[k] for k in ['start','mass','width','delay','seed','force','reused']}
        x=round(50*t0)+(12 if row['mass']==1.8 else 40)
        entry=dict(name=label,lo=lo,hi=hi,initial=x,**meta,lines=[])
        for ctrl,raw,color in p:
            r,d=series(raw)
            active=summary(raw)
            segments.append(dict(case=label,controller=ctrl,**active))
            d={k:v for k,v in d.items() if k!='velocity_mm_s'}
            for j in range(lo,hi+1):
                samples.append(dict(case=label,controller=ctrl,sample=j,**{k:v[j] for k,v in d.items()}))
            keys=['error_mm','measurement_m','signed_residual_mm','estimated_force_N','applied_N','alpha','actual_load_N']
            entry['lines'].append(dict(label=ctrl,trace=local(ROOT/raw),nrmse=r['nrmse'],
                                      **{k:np.round(d[k][lo:hi+1],8).tolist() for k in keys}))
        data.append(entry)
    export(OUT/'replay-segments.csv',segments)
    export(OUT/'replay-samples.csv',samples)
    return data


def audits():
    totals={}
    phases=(*DEV,'fresh','challenge','long')
    for phase in phases:
        audit=read(OUT/phase/'independent-raw-audit.json')
        gap=read(OUT/(phase+'-gap-check.json'))
        assert audit['passed'] and audit['python']=='3.9.13'
        assert gap['audit_sha256']==sha(OUT/phase/'independent-raw-audit.json')
        for key in ('records','schedule_steps','sampled_epigraph_QPs','sampled_posterior_state_checks',
                    'extra_posterior_checks','extra_gap_checks','gaps_above_1e_minus_7','width_active_cases','width_active_steps'):
            totals[key]=totals.get(key,0)+audit[key]
        for key in ('max_physical_error','max_metric_error','max_sampled_epigraph_KKT','max_sampled_posterior_state_error',
                    'max_extra_posterior_error','max_gap_bound'):
            totals[key]=max(totals.get(key,0),audit[key])
        totals['max_quadratic_gap_bound']=max(totals.get('max_quadratic_gap_bound',0.),gap['max_quadratic'])
    save(OUT/'audit-totals.json',totals)
    return totals


def main():
    frozen=checked()
    receipt=read(FROZEN/'validation-receipt.json')
    assert receipt['frozen_selection_sha256']==sha(FILE)
    assert WIN==34 and receipt['paired_sha256']==sha(OUT/'fresh-pairs.json')
    index=read(FROZEN/'observed-input-index.json')
    for phase in ('fresh','long'):
        for key in read(OUT/phase/'plan.json')['input_sha256']:
            assert key not in index
            index[key]='C34/'+phase
    assert len(index)==5268
    save(OUT/'observed-after-validation.json',index)
    dev=dev_report()
    fresh=records('fresh')
    assert len(set(r['input_sha256'] for r in dev+fresh))==2040
    data=dict(development=grouped(dev),fresh=grouped(fresh))
    save(OUT/'grouped-metrics.json',data)
    export(OUT/'regressions.csv',[r for r in dev+fresh if r['delta_pp']>0])
    print('groups',data['fresh']['all'],flush=True)
    delta_plot(fresh,'fresh')
    stress_plot(fresh)
    history_plot()
    recovery_plot()
    replays=replay_data(dev,fresh)
    failed=failures()
    titles={'history':'改变动作的时间界限','heavy':'重质量换噪声','heavy-history':'重质量速度与动作历史',
            'light':'轻质量的两条新反例','stress':'32 条压力检查','stress-pair':'修复的两条压力工况',
            'fresh':'新输入的改善与退步','paired':'旧反例及同噪声长脉冲','weights':'同历史的脉宽权重',
            'selection':'候选与筛选','screen':'被淘汰的两种激进方案','development':'开发回归','recovery':'120 秒恢复'}
    charts=[dict(title=v,png=local(DESIGN/f'preview-repair-07-{k}.png'),svg=local(DESIGN/f'preview-repair-07-{k}.svg'))
            for k,v in titles.items()]
    obj=dict(groups=data,receipt=receipt,audits=audits(),replays=replays,failed=failed,charts=charts,
             bounds=csv_rows(OUT/'history-bounds.csv'),dev=dev,fresh=fresh)
    page=(ROOT/'scripts/preview_width_report.html').read_text(encoding='utf-8')
    script=(ROOT/'scripts/preview_width_report.js').read_text(encoding='utf-8')
    (OUT/'report.html').write_text(page.replace('/*DATA*/',json.dumps(obj,ensure_ascii=False,allow_nan=False,separators=(',',':')))
                                    .replace('/*SCRIPT*/',script),encoding='utf-8')
    print(len(replays),'replays,',len(charts),'charts,',len(failed),'failed individual runs')


if __name__=='__main__' and '--dev' not in sys.argv:
    main()
