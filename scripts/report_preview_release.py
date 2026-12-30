"""Archive paired metrics, all failures, navigable evidence and plots. No simulation."""
import argparse
import json
import os
from pathlib import Path
import statistics

from diagnose_preview_release import plt, np, export, csv_rows, save, extract, costs, DESIGN, COLORS
from study_preview_release import ROOT, OUT, OLD, read, sha, atomic_json
from advance_preview_release import FROZEN, FILE, checked, long_pass

CID = read(FILE)['chosen']['candidate_id']
LABELS = ('C20','C22',f'C{CID}')
OLD_CASES = read(OLD/'regression/plan.json')['cases']+read(OLD/'fresh/plan.json')['cases']
TEMPLATE = ROOT/'scripts/preview_release_report.html'


def relative(path):
    return Path(os.path.relpath(path,OUT)).as_posix()


def plot_pair(rows,name,title):
    fig,axes=plt.subplots(1,2,figsize=(12.5,4.6),layout='constrained')
    ax,delta=axes
    for sign,label,color,mark in [(-1,'负向','#136c7a','o'),(0,'无载','#7f5ea6','D'),(1,'正向','#ce6a33','^')]:
        subset = [p for p in rows if np.sign(p['force'])==sign]
        x,y = [[p[k] for p in subset] for k in ('C22_pct',LABELS[-1]+'_pct')]
        ax.scatter(x,y,s=22,color=color,marker=mark,label=label,alpha=.65,edgecolors='white',linewidths=.3)
        delta.scatter([p['C22_pct'] for p in subset],[p['delta_pp'] for p in subset],
                      s=23,color=color,marker=mark,alpha=.65,edgecolors='white',linewidths=.3)
    maximum = max([5.25]+[max(p['C22_pct'],p[LABELS[-1]+'_pct'])+.22 for p in rows])
    ax.plot([0,maximum],[0,maximum],lw=1,ls='--',color='#647585')
    ax.axvline(5,ls=':',color='#aa452c')
    ax.axhline(5,ls=':',color='#aa452c')
    ax.set(xlim=(.4,maximum),ylim=(.4,maximum),xlabel='C22 NRMSE / %',ylabel=LABELS[-1]+' NRMSE / %')
    ax.legend(loc='upper left',ncol=3,frameon=False)
    delta.axhline(0,ls='--',color='#647585',lw=1)
    delta.set(xlabel='C22 NRMSE / %',ylabel='配对差值 / 百分点')
    for a,subtitle in zip(axes,['虚线下方为改善，点线为 5% 门槛','正值为退步，负值为改善']):
        a.set_title(subtitle,loc='left',fontsize=11)
        a.grid(alpha=.15)
    fig.suptitle(title,weight='bold',fontsize=15)
    save(fig,name)


def annotate(phase,items,cases):
    data = []
    for i,(row,item) in enumerate(zip(items,cases,strict=True)):
        assert row['index']==i
        cfg = item['config']
        s,d=cfg['conditions'],cfg['disturbance']
        info = dict(index=i,origin=(f'05 fresh #{i-1132}' if i>=1132 else f'05 regression #{i}')
                    if phase=='development' else f'06 fresh #{i}',family=item['family'],
                    mass_kg=cfg['plant']['mass_kg'],delay_s=s['measurement_delay_s'],seed=s['seed'],
                    force=d['amplitude'],start_s=d['start_s'],width_s=d['pulse_width_s'],
                    reused_C22=row['reused'],input_sha256=row['input_sha256'])
        for j,label in enumerate(LABELS):
            info[label+'_pct']=row['nrmse'][j]*100
            info[label+'_variation']=row['variation'][j]
            info[label+'_pass']=row['passed'][j]
            info[label+'_trace']=relative(ROOT/row['traces'][j])
        info['delta_pp']=(row['nrmse'][2]-row['nrmse'][1])*100
        info['max_pct']=max(row['nrmse'])*100
        data.append(info)
    export(OUT/(phase+'-metrics.csv'),data)
    return data


def summary(rows):
    result = {}
    for label in LABELS:
        vs = [p[label+'_pct'] for p in rows]
        peak = max(rows,key=lambda p:p[label+'_pct'])
        result[label]=dict(passed=sum(p[label+'_pass'] for p in rows),mean=statistics.mean(vs),
                           worst=max(vs),index=peak['index'],max_action=max(p[label+'_variation'] for p in rows))
    return dict(cases=len(rows),stats=result,better=sum(r['delta_pp']<0 for r in rows),
                same=sum(r['delta_pp']==0 for r in rows),worse=sum(r['delta_pp']>0 for r in rows))


def groups(data):
    return {label:summary([r for r in data if test(r)]) for label,test in [
            ('全部',lambda r:True),('负向',lambda r:r['force']<0),('无载',lambda r:r['force']==0),
            ('正向',lambda r:r['force']>0),('重质量端点',lambda r:r['mass_kg']==1.8)]}


def plot_ablation():
    rows = read(OUT/'diagnosis/results.json')
    fig,axes=plt.subplots(1,2,figsize=(12.3,4.4),layout='constrained')
    for i,ax in enumerate(axes):
        values = []
        for cid in (22,*range(24,32)):
            if cid==22:
                values.append([read(OLD/f'fresh/preview-c22-{j}/result.json')['nrmse']*100
                               for j in ((280,281) if i==0 else (270,271))])
            else:
                values.append([next(r['nrmse']*100 for r in rows if r['case_index']==j and r['candidate_id']==cid)
                               for j in (2*i,2*i+1)])
        values = np.array(values)
        for j,color in enumerate(['#08796b','#c25432']):
            ax.scatter(np.arange(9)+.16*j-.08,values[:,j],color=color,s=45,label=['0.60 s','2.40 s'][j])
        ax.set_xticks(np.arange(9),['C22']+[f'C{k}' for k in range(24,32)])
        ax.axhline(5,ls='--',color='#a33132')
        ax.axvspan(CID-23-.38,CID-23+.38,color='#78cbb8',alpha=.18)
        ax.grid(axis='y',alpha=.15)
        ax.set(ylim=(3.7,5.85),ylabel='NRMSE / %')
        ax.set_title(['7.20 s 加载    ·    第五组 #280、#281','7.50 s 加载    ·    第五组 #270、#271'][i],loc='left')
        ax.legend(ncol=2,frameon=False,loc='lower left')
    fig.suptitle('早响应的代价    |    同一噪声下把加载推迟 0.30 秒，弱信号触发可能带来退步',fontsize=14,weight='bold')
    save(fig,'ablation')


def plot_long():
    rows = sorted(read(OUT/'long/results.json'),key=lambda r:r['case_index'])
    fig,axes = plt.subplots(1,2,figsize=(12,4.4),layout='constrained')
    for r in rows:
        i=r['case_index']
        trace=csv_rows(OUT/r['trace_file'])
        ts = np.array([float(v['time_s']) for v in trace])
        err = np.array([1000*abs(float(v['output'])-float(v['reference'])) for v in trace])
        assert abs(max(err[ts>=110-1e-8])/1000-r['tail_max_error'])<1e-12
        span=(ts>=10.2)&(ts<=22.)
        axes[0].plot(ts[span],err[span],lw=.85,color=COLORS[i//4],alpha=.7)
        axes[1].bar(i,1000*r['tail_max_error'],color=COLORS[i//4])
    axes[0].set(xlabel='时间 / s',ylabel='绝对偏差 / mm',xlim=(10.2,22))
    axes[1].set(xlabel='长时输入编号',ylabel='末 10 s 最大绝对偏差 / mm',ylim=(0,11),xticks=np.arange(12))
    for ax,title in zip(axes,['最后可能撤载后的恢复','末段限值 10 mm']):
        ax.axhline(10,ls='--',color='#a33132')
        ax.grid(axis='y',alpha=.15)
        ax.set_title(title,loc='left')
    fig.suptitle('12 条独立的 120 秒仿真    |    0–7 为脉冲，8–11 为无载',fontsize=14,weight='bold')
    save(fig,'recovery')


def critical_plots(fresh):
    """Show each new counterexample, including those affecting only a baseline."""
    worst = max(fresh,key=lambda r:r[LABELS[-1]+'_pct'])
    selected = [worst]+[r for r in fresh if r!=worst and not all(r[l+'_pass'] for l in LABELS)]
    links = []
    for p in selected:
        fig,axes=plt.subplots(3,1,figsize=(11.8,7.4),sharex=True,layout='constrained')
        start,end = p['start_s'],p['start_s']+p['width_s']
        lo,hi=(max(.5,start-1.),min(12.,end+1.4)) if p['force'] else (.5,12.)
        for color,label in zip(COLORS,LABELS):
            _,d = extract(OUT/p[label+'_trace'])
            t = d['time_s']
            span = (t>=lo)&(t<=hi)
            for ax,key,unit in zip(axes,['error_mm','estimated_force_N','applied_N'],
                                   ['偏差 / mm','估计负载 / N','实控力 / N']):
                ax.plot(t[span],d[key][span],color=color,lw=1.8,ls='--' if label=='C20' else '-',
                        label=label+'   %.6f%%'%p[label+'_pct'])
                ax.set(xlim=(lo,hi),ylabel=unit)
        for ax in axes:
            if p['force']:
                ax.axvspan(start,end,color='#e8b766',alpha=.15)
            ax.grid(alpha=.15)
        axes[0].margins(y=.28)
        axes[0].legend(loc='upper left',ncol=3,frameon=False,fontsize=9)
        axes[2].set_xlabel('时间 / s')
        fig.suptitle('第六组 #%d    |    %.3f kg    ·    %.2f s 延迟    ·    %.3f N    ·    噪声 %d'%(
            p['index'],p['mass_kg'],p['delay_s'],p['force'],p['seed']),fontsize=14,weight='bold')
        name='fresh-%03d'%p['index']
        save(fig,name)
        links.append(relative(DESIGN/('preview-repair-06-'+name+'.png')))
    return links


def replays(dev,fresh):
    chosen = [dev[i] for i in (1412,1413,1402,1403,1110,1058)]
    chosen += sorted((r for r in fresh if not all(r[l+'_pass'] for l in LABELS)),key=lambda r:-r['max_pct'])
    for key in [LABELS[-1]+'_pct','delta_pp',LABELS[-1]+'_variation']:
        chosen.append(max(fresh,key=lambda r:r[key]))
    chosen.append(min(fresh,key=lambda r:r['delta_pp']))
    selected = {r['origin']:r for r in chosen}
    data,segments={},[]
    for name,row in selected.items():
        series=[]
        for label in LABELS:
            path=OUT/row[label+'_trace']
            r,d=extract(path)
            assert r['input_sha256']==row['input_sha256']
            if row['force']:
                segments.append(dict(origin=name,controller=label,**costs(r,d)))
            series.append({key:np.round(d[key],7).tolist() for key in
                           ['error_mm','measurement_m','estimated_force_N','applied_N','offset_mm','actual_load_N']})
        data[name]=dict(row=row,series=series)
    export(OUT/'replay-segments.csv',segments)
    return data


def plot_noise_comparison(dev, fresh):
    """Compare the selected controller under two noise histories, plus a width control."""
    cases = (dev[1412], fresh[268], fresh[269])
    keys = ('mass_kg','delay_s','force','start_s')
    assert all(len({p[key] for p in cases})==1 for key in keys)
    assert cases[0]['width_s']==cases[1]['width_s']==.6 and cases[2]['width_s']==2.4
    assert cases[0]['seed']!=cases[1]['seed']==cases[2]['seed']
    data = [extract(OUT/p[LABELS[-1]+'_trace'])[1] for p in cases]
    for name in ('measurement_m','estimated_force_N','applied_N','requested_N'):
        assert np.array_equal(data[1][name][:396],data[2][name][:396])
    assert data[1]['measurement_m'][396]!=data[2]['measurement_m'][396]
    export(OUT/'noise-comparison.csv',[
        dict(origin=p['origin'],seed=p['seed'],sample=k,**{key:arr[k] for key,arr in d.items()})
        for p,d in zip(cases,data) for k in range(350,431)])
    fig,axes=plt.subplots(2,2,figsize=(12.6,7),layout='constrained',sharex=True)
    labels=('第五组 #280 · 短','第六组 #268 · 短','第六组 #269 · 长')
    for ax,key,unit in zip(axes.flat,['estimated_force_N','applied_N','error_mm','ise'],
                           ['估计负载 / N','实际控制力 / N','位置偏差 / mm','累计平方误差积分 / mm²·s']):
        for i,d in enumerate(data):
            t=d['time_s']
            # Integral at t excludes the interval that starts at t.
            v=d[key] if key!='ise' else np.r_[np.zeros(26),.02*np.cumsum(d['error_mm'][25:-1]**2)]
            window = (t>=7.76-1e-10)&(t<=8.30+1e-10)
            ax.plot(t[window],v[window],label=labels[i],color=('#08796b','#c25432','#687995')[i],
                    linestyle=('-','-','--')[i],marker='o' if i==1 else None,ms=3,
                    drawstyle='steps-post' if key=='applied_N' else 'default',lw=2)
        ax.axvline(7.80,color='#707780',ls=':',lw=1.1)
        ax.axvline(7.92,color='#765c94',ls=':',lw=1.1)
        if key=='ise':
            ax.axhline(7187.5,color='#92302c',ls='--',lw=1.1)
            ax.set_ylim(4500,7850)
            ax.text(7.77,7320,'5% 限额  7,187.5',color='#92302c')
        ax.set(xlim=(7.76,8.30),ylabel=unit)
        ax.grid(alpha=.15)
    axes[0,0].set_ylim(-2.2,.82)
    axes[0,0].legend(loc='upper left',frameon=False,ncol=3,fontsize=9,columnspacing=.9,handlelength=1.5)
    for ax in axes[1]:
        ax.set_xlabel('时间 / s')
    fig.suptitle('C29 撤载对照    |    7.80 s 短脉冲结束，7.92 s 首次可能从测量区分脉宽',weight='bold',fontsize=14)
    save(fig,'noise')


def main(dev_only):
    snap=checked()
    dev=annotate('development',read(OUT/'development-pairs.json'),OLD_CASES)
    plot_pair(dev,'development','开发回归    |    同一输入比较 C22 与 '+LABELS[-1])
    plot_ablation()
    stats={'development':groups(dev)}
    print(stats,flush=True)
    if dev_only:
        return
    receipt=read(FROZEN/'validation-receipt.json')
    assert receipt['frozen_selection_sha256']==sha(FILE) and receipt['paired_sha256']==sha(OUT/'fresh-pairs.json')
    fresh=annotate('fresh',read(OUT/'fresh-pairs.json'),read(OUT/'fresh/plan.json')['cases'])
    stats['fresh']=groups(fresh)
    stats['cohorts']={label:summary(fresh[a:b]) for label,a,b in
                     [('常规',0,172),('边界换噪声',172,268),('相邻起点',268,292)]}
    print(stats['fresh'],flush=True)
    atomic_json(OUT/'grouped-metrics.json',stats)
    plot_pair(fresh,'fresh','未参与选择的 292 条输入    |    C22 与 '+LABELS[-1])
    plot_long()
    plot_noise_comparison(dev,fresh)
    data=replays(dev,fresh)
    failures=[]
    for phase in ('diagnosis','screen','regression','fresh','challenge','long'):
        for r in read(OUT/phase/'results.json'):
            if (long_pass(r) if phase=='long' else r['passed']):
                continue
            failures.append(dict(stage=phase,candidate=r['candidate_id'],local_index=r['case_index'],
                                 input_sha256=r['input_sha256'],nrmse=r['nrmse'],variation=r['input_variation_rate'],
                                 trace=r['trace_file']))
    export(OUT/'all-failures.csv',failures)
    audits={p:read(OUT/p/'independent-raw-audit.json') for p in ('diagnosis','screen','regression','fresh','challenge','long')}
    steps = {p:{k:v for k,v in a.items() if k in ('records','schedule_steps','sampled_epigraph_QPs',
             'max_sampled_epigraph_KKT','sampled_posterior_state_checks','extra_posterior_checks',
             'causal_prefix_pairs','max_metric_error','max_physical_error','gaps_above_1e_minus_7',
             'max_gap_bound','extra_gap_checks','passed')} for p,a in audits.items()}
    atomic_json(OUT/'audit-totals.json',steps)
    segments=[r for r in csv_rows(OUT/'failure-segments.csv') if r['candidate'] in ('20','22',str(CID))
              and r['old_index'] in ('280','281')]
    info=dict(labels=LABELS,dev=dev,fresh=fresh,receipt=receipt,groups=stats,selection=snap['chosen'],
              plots=critical_plots(fresh),
              segments=segments,
              replays=data,failures=failures,audits=steps,
              diagnostic=read(OUT/'diagnosis/summary.json')['candidates'])
    html=TEMPLATE.read_text(encoding='utf-8').replace('__LOGIC__',TEMPLATE.with_suffix('.js').read_text(
        encoding='utf-8')).replace('__PAYLOAD__',json.dumps(info,ensure_ascii=False,
                separators=(',',':'),allow_nan=False).replace('</','<\\/'))
    (OUT/'report.html').write_text(html,encoding='utf-8')
    print('Report ready',len(data),'replays',len(failures),'failed runs')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--development',action='store_true')
    main(parser.parse_args().development)
