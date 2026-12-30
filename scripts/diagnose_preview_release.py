"""Export causal samples, interval costs and plots for the original paired failures."""
import csv
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from scipy.signal import cont2discrete, dlsim

from study_preview_release import ROOT, OLD, OUT, read, sha, atomic_json

plt.rcParams.update({'font.family':'Microsoft YaHei','axes.unicode_minus':False,'svg.fonttype':'path',
                     'axes.spines.top':False,'axes.spines.right':False,'axes.edgecolor':'#b0bac2',
                     'axes.labelcolor':'#344a60','text.color':'#19364c','axes.titlecolor':'#19364c',
                     'xtick.color':'#446174','ytick.color':'#446174','font.size':10.5})
COLORS = ['#8994a0','#c25432','#08796b']
DESIGN = ROOT/'docs/design'


def save(fig, name):
    for ext in ['png','svg']:
        fig.savefig(DESIGN/('preview-repair-06-'+name+'.'+ext),dpi=165,bbox_inches='tight',facecolor='white')
    plt.close(fig)


def csv_rows(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def export(path, rows):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w = csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def extract(path):
    raw = csv_rows(path)
    log = csv_rows(path.with_name('observer.csv'))
    r = read(path.with_name('result.json'))
    assert sha(path)==r['trace_sha256']
    a = lambda name:np.array([float(row[name]) for row in raw[:-1]])
    b = lambda name:np.array([float(row.get(name,0)) for row in log])
    m = r['estimated_mass']
    system = cont2discrete((np.array([[0.,1.],[-4/m,-.6/m]]),np.array([[0.],[1/m]]),
                            np.eye(2),np.zeros((2,1))),.02)
    nominal = dlsim(system,a('applied_input'))[1][:,0]
    delay = round(r['controller']['sampling']['measurement_delay_s']/.02)
    residual = a('measurement')-np.roll(nominal,delay)
    avg = np.convolve(residual,np.ones(5)/5,mode='full')[:len(log)]
    assert np.max(abs(abs(avg[100:])-b('averaged_residual')[100:]))<1e-9
    data = dict(time_s=a('time_s'),error_mm=1000*(a('output')-a('reference')),
                measurement_m=a('measurement'),prediction_no_load_m=np.roll(nominal,delay),
                signed_residual_mm=residual*1000,abs_mean_5_mm=b('averaged_residual')*1000,
                estimated_force_N=b('estimated_disturbance'),actual_load_N=a('disturbance'),
                applied_N=a('applied_input'),requested_N=a('requested_input'),
                offset_mm=1000*(b('internal_target')+b('reserve_extra_m')-a('reference')))
    return r,data


def costs(r,d):
    force = d['actual_load_N']
    on,off = np.flatnonzero(force)[[0,-1]]
    off+=1
    delay = round(r['controller']['sampling']['measurement_delay_s']/.02)
    cuts = [25,60,on,on+delay+1,off,600]
    err = d['error_mm']
    split = [float(.02*e@e) for e in np.split(err,cuts)[1:-1]]
    assert abs(sum(split)-(.5*r['nrmse']*1000)**2*11.5)<1e-6
    return dict(zip(['startup','before_load','before_first_signal','remaining_load','after_release'],split),
                total=sum(split),trough_mm=float(np.min(err[on:off])),
                post_peak_mm=float(np.max(err[off:])),at_load_mm=float(err[on]),
                first_limit_s=float(np.flatnonzero(d['applied_N'][on:]>=5-1e-8)[0]+on)*.02
                if np.any(d['applied_N'][on:]>=5-1e-8) else None)


def main():
    cid = read(OUT/'shortlist.json')['eligible'][0]
    samples,segments = [],[]
    traces = {}
    for idx in (280,281,270,271):
        dx = [280,281,270,271].index(idx)
        for i in [20,22,*range(24,32)]:
            folder = OLD/f'fresh/preview-c{i}-{idx}' if i<=22 else OUT/f'diagnosis/preview-c{i}-{dx:03d}'
            r,d = extract(folder/'trace.csv')
            traces[idx,i] = d
            info = dict(old_index=idx,candidate=i)
            segments.append(dict(**info,nrmse=r['nrmse'],passed=r['passed'],**costs(r,d),
                                 trace=(folder/'trace.csv').relative_to(ROOT).as_posix()))
            if idx in (280,281):
                for k in range(350,511):
                    samples.append(dict(**info,**{name:value[k] for name,value in d.items()}))
    for i in [20,22,*range(24,32)]:
        for key in ('measurement_m','requested_N','applied_N'):
            a,b = traces[280,i][key],traces[281,i][key]
            assert np.array_equal(a[:396],b[:396])
        assert traces[280,i]['measurement_m'][396]!=traces[281,i]['measurement_m'][396]
    export(OUT/'failure-samples.csv',samples)
    export(OUT/'failure-segments.csv',segments)
    replays = []
    for idx,tag in [(280,'130955-90766b'),(281,'131007-cbe348')]:
        old = OLD/f'fresh/preview-c22-{idx}'
        run = ROOT/('outputs/preview-010-run-20261214-'+tag)
        evidence = {f:sha(run/f) for f in ('trace.csv','observer.csv')}
        assert all(sha(old/name)==value for name,value in evidence.items())
        replays.append(dict(old_index=idx,replay=run.relative_to(ROOT).as_posix(),sha256=evidence,
                            nrmse=read(run/'run.json')['nrmse']))
    atomic_json(OUT/'reproduction.json',dict(replays=replays,paired_actions_equal_through_s=7.90,
                first_distinct_measurement_s=7.92,controllers=[20,22,*range(24,32)]))
    fig,axes = plt.subplots(3,2,figsize=(13,8.5),sharex='col',layout='constrained')
    for col,(idx,stop) in enumerate([(280,8.6),(281,10.45)]):
        axes[0,col].set_title(f'第五组 #{idx}    ·    脉宽 {0.6 if idx==280 else 2.4:.2f} s',loc='left',weight='bold')
        for color,i in zip(COLORS,[20,22,cid]):
            d = traces[idx,i]
            for ax,key,unit in zip(axes[:,col],['error_mm','applied_N','offset_mm'],
                                   ['位置偏差 / mm','实际控制力 / N','内部目标偏移 / mm']):
                window = (d['time_s']>=6.44)&(d['time_s']<=stop+.02)
                ax.plot(d['time_s'][window],d[key][window],label=f'C{i}',lw=2 if i==cid else 1.5,
                        color=color,ls='--' if i==20 else '-',zorder=3 if i==20 else 2,
                        drawstyle='steps-post' if key=='offset_mm' else 'default')
                ax.set(xlim=(6.45,stop),ylabel=unit)
        for ax in axes[:,col]:
            ax.grid(alpha=.18)
            ax.axvspan(7.2,7.8 if idx==280 else 9.6,color='#e8b766',alpha=.14)
            ax.axvline(7.92,lw=1,color='#6d537a',ls=':')
        axes[0,col].set_ylim(-160,180)
        axes[0,col].legend(ncol=3,frameon=False,loc='upper left')
        axes[2,col].set_xlabel('时间 / s')
    fig.suptitle('同噪声长短脉冲对照    |    浅黄为真实负载区间，虚线标记首次可区分测量',fontsize=15,weight='bold')
    save(fig,'counterexamples')
    fig,axes = plt.subplots(3,2,figsize=(12,8),sharex='col',layout='constrained')
    for col,(idx,begin,end) in enumerate([(280,7.18,7.48),(280,7.76,8.08)]):
        for ax,key,unit in zip(axes[:,col],['signed_residual_mm','estimated_force_N','applied_N'],
                               ['有符号残差 / mm','估计负载 / N','实际控制力 / N']):
            for i,label,color,style in [(22,'C22 短脉冲',COLORS[1],'-'),(24,'C24 短脉冲','#7958a5','--'),
                                        (cid,f'C{cid} 短脉冲',COLORS[2],':')]:
                d = traces[idx,i]
                window = (d['time_s']>=begin-1e-9)&(d['time_s']<=end+1e-9)
                ax.plot(d['time_s'][window],d[key][window],color=color,ls=style,lw=1.8,marker='o',ms=3,label=label)
            if col:
                d = traces[281,22]
                ax.plot(d['time_s'][window],d[key][window],color=COLORS[0],ls='--',lw=1.4,label='C22 长脉冲')
            ax.set(xlim=(begin,end),ylabel=unit)
            ax.grid(alpha=.18)
            ax.axvline(7.92 if col else 7.32,color='#544862',ls=':')
        axes[2,col].set_xlabel('时间 / s')
        axes[0,col].set_title(['加载    ·    7.32 s 首次可能观测','撤载    ·    7.92 s 首次可能区分'][col],loc='left')
        axes[1,col].set_ylim(-2.15,.85)
        axes[1,col].legend(ncol=2,frameon=False,fontsize=9,loc='upper right')
    fig.suptitle('位置残差相对无载预测    |    同一时刻的延迟测量减去对应采样拍的模型输出',fontsize=14,weight='bold')
    save(fig,'decisions')
    for s in segments:
        if s['old_index']<280 or s['candidate'] not in (20,22,cid):
            continue
        print(s)


if __name__=='__main__':
    main()
