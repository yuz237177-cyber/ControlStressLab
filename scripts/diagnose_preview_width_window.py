"""Read-only analysis of completed runs. All time-series costs use the external step."""
from functools import lru_cache
from pathlib import Path

from diagnose_preview_release import plt,np,DESIGN,csv_rows,extract,costs,export
from study_preview_width_window import ROOT,OUT,OLD,read,sha,pool
from advance_preview_width_window import save

BASE,ALT,RED,INK,FAINT = '#616f86','#007b71','#c34728','#162e48','#e8f1f4'
WIN = read(OUT/'shortlist.json')['eligible'][0]
LABEL = 'C'+str(WIN)


def plot(fig,name):
    for ext in ('svg','png'):
        fig.savefig(DESIGN/f'preview-repair-07-{name}.{ext}',dpi=160,bbox_inches='tight',facecolor='white')
    plt.close(fig)


@lru_cache(maxsize=42)
def series(name):
    path = ROOT/name
    r,d = extract(path)
    log = csv_rows(path.with_name('observer.csv'))
    d.update(alpha=np.array([float(v['duration_log_odds_used']) for v in log]),
             window=np.array([int(v.get('width_window_active')=='True') for v in log]))
    return r,d


def summary(name):
    r,d = series(name)
    c = costs(r,d)
    i,j = np.flatnonzero(d['actual_load_N'])[[0,-1]]
    reverse = np.flatnonzero(d['applied_N'][j+1:]<0)
    active = np.flatnonzero(d['window'])
    return dict(nrmse=r['nrmse'],variation=r['input_variation_rate'],passed=r['passed'],
                load_s=i*.02,release_s=(j+1)*.02,
                load_integral=c['before_first_signal']+c['remaining_load'],
                recovery_integral=c['after_release'],total_integral=c['total'],margin=7187.5-c['total'],
                low_mm=c['trough_mm'],post_peak_mm=c['post_peak_mm'],limit_s=c['first_limit_s'],
                negative_s=(j+1+reverse[0])*.02 if reverse.size else None,
                first_active_s=active[0]*.02 if active.size else None,
                last_active_s=active[-1]*.02 if active.size else None,trace=name)


def axes_style(ax):
    ax.grid(axis='y',color='#d8e1e8',lw=.8)
    ax.set_axisbelow(True)


def curves(name,heading,panels,limits,legend=None):
    """Each panel has a title and an ordered list of (label,path,color)."""
    fig,axes = plt.subplots(3,len(panels),figsize=(12,7.7),sharex='col',squeeze=False)
    fig.suptitle(heading,x=.065,ha='left',fontsize=16,fontweight='bold',y=.997,color=INK)
    for col,(title,lines) in enumerate(panels):
        axes[0,col].set_title(title,loc='left',pad=11,fontsize=11.5)
        _,last=series(lines[-1][1])
        ii=np.flatnonzero(last['window'])
        t=last['time_s']
        js=np.flatnonzero(last['actual_load_N'])
        for j,(key,label) in enumerate([('error_mm','位置偏差 / mm'),('estimated_force_N','估计扰动力 / N'),('applied_N','执行力 / N')]):
            ax=axes[j,col]
            axes_style(ax)
            ax.axhline(0,color='#9aabb5',lw=.7)
            if ii.size:
                ax.axvspan(ii[0]*.02,(ii[-1]+1)*.02,color='#d3eee8',alpha=.75,zorder=0)
            if js.size:
                for x in (js[0]*.02,(js[-1]+1)*.02):
                    ax.axvline(x,color='#647682',ls=':',lw=1.1)
            if j==1:
                ax.step(t,last['actual_load_N'],where='post',c='#c09749',ls=':',lw=1.7,label='真值（离线）')
            for n,(text,trace,color) in enumerate(lines):
                data=series(trace)[1]
                ax.plot(t,data[key],label=text,c=color,ls='--' if n==0 else '-',lw=1.8,
                        drawstyle='steps-post' if j==2 else 'default')
            if not col:
                ax.set_ylabel(label)
            ax.set_xlim(*limits)
            if j==0:
                shown = (t>=limits[0]) & (t<=limits[1])
                values = np.hstack([series(z)[1][key][shown] for _,group in panels for _,z,_ in group])
                ax.set_ylim(min(-20,values.min()-15),max(25,values.max()+40))
                ax.legend(loc='upper right',ncol=len(lines),fontsize=9,framealpha=.9,edgecolor='none')
            if j==2:
                ax.set_ylim(-5.6,5.6)
            if j==2:
                ax.set_xlabel('时间 / s')
    fig.text(.065,.003,legend or '浅绿带为临时先验生效区间，竖虚线为实际加载或撤载。金色点线为真实扰动力，仅用于离线解释。',fontsize=9.5)
    fig.tight_layout(rect=(0,.025,1,.97),h_pad=.75,w_pad=1.5)
    plot(fig,name)


def original():
    cases,pairs=pool()
    recorded=[]
    for num,idx in ((268,1692),(269,1693),(280,1412)):
        # The original review of 280 used the sixth group's diagnostic replay.
        old=OLD/('diagnosis/preview-c29-000' if num==280 else f'challenge/preview-c29-{num-208:03d}')
        replay=ROOT/f'outputs/preview-before-07-c29-{num}'
        a=read(replay/'run.json')
        assert a['input_sha256']==pairs[idx]['input_sha256'] and a['nrmse']==pairs[idx]['nrmse'][2]
        hashes={}
        for f in ('trace.csv','observer.csv'):
            assert sha(replay/f)==sha(old/f)
            hashes[f]=sha(replay/f)
        recorded.append(dict(number=num,input_sha256=a['input_sha256'],nrmse=a['nrmse'],sha256=hashes,
                             archived=old.relative_to(ROOT).as_posix(),replay=replay.relative_to(ROOT).as_posix()))
    save(OUT/'reproduction.json',recorded)
    samples,segs=[],[]
    names={29:[pairs[i]['traces'][2] for i in (1692,1693)]}
    for cid in range(32,40):
        names[cid]=[f'outputs/preview-repair-07/diagnosis/preview-c{cid}-{i:03d}/trace.csv' for i in (0,1)]
    for cid,both in names.items():
        a,b=[series(f)[1] for f in both]
        for key in ('measurement_m','applied_N','estimated_force_N','alpha'):
            assert np.array_equal(a[key][:396],b[key][:396])
        assert a['measurement_m'][396]!=b['measurement_m'][396]
        for i,name in enumerate(both):
            segs.append(dict(group=6,index=268+i,controller=cid,**summary(name)))
            d=series(name)[1]
            for k in range(350,506):
                samples.append(dict(case=268+i,controller=cid,sample=k,**{key:v[k] for key,v in d.items()}))
    for i in (6,7):
        for cid,path in ((29,pairs[1406+i]['traces'][2]),
                         (WIN,f'outputs/preview-repair-07/diagnosis/preview-c{WIN}-{i:03d}/trace.csv')):
            segs.append(dict(group=5,index=274+i,controller=cid,**summary(path)))
    export(OUT/'diagnosis-samples.csv',samples)
    export(OUT/'diagnosis-segments.csv',segs)
    curves('paired','同一噪声下，短脉冲需要更早制动，长脉冲仍需支撑',
           [(f'第六组 #{268+i}   ·   '+['0.60 s 短脉冲','2.40 s 长脉冲'][i],
             [('C29',names[29][i],BASE),(LABEL,names[WIN][i],ALT)]) for i in (0,1)],(7.14,8.65))
    base=pairs[1609]['traces'][2]
    screen=lambda cid:f'outputs/preview-repair-07/screen/preview-c{cid}-007/trace.csv'
    for cid,name in [(29,base)]+[(c,screen(c)) for c in (34,35,39)]:
        segs.append(dict(group=6,index=185,controller=cid,**summary(name)))
    export(OUT/'screen-185-segments.csv',segs[-4:])
    curves('screen','持续负载下的代价  ·  第六组 #185，1.20 s 加载，3.60 s 撤载',
           [(f'C{cid}   ·   α = −5   ·   '+why,[('C29',base,BASE),(f'C{cid}',screen(cid),RED),
                                            (LABEL,screen(WIN),ALT)]) for cid,why in [(35,'较早切换'),(39,'较晚切换')]],
           (1.10,4.35),'浅绿带标记 C34 窗口。竖虚线为实际加载与撤载，金色点线为真实扰动力。三条曲线采用同一输入。')
    print('verified',len(recorded),'replays,',len(samples),'samples',flush=True)
    for s in [s for s in segs if s['index'] in (268,269,185) and s['controller'] in (29,34,35)]:
        print(s['index'],s['controller'],*[round(s[k],5) for k in ('load_integral','recovery_integral','total_integral','post_peak_mm')])


if __name__=='__main__':
    original()
