"""Post-hoc linear decomposition of the heavy plant with two paired noise traces.

The logged controls are fixed. The signal decomposition describes realized trajectories.
No counterfactual feedback, tuning or access to true plant state in the controller.
"""
from scipy.signal import cont2discrete,dlsim
from diagnose_preview_width_window import (ROOT,OUT,read,series,export,curves,plot,axes_style,
                                           plt,np,RED,ALT,BASE)


def simulate(u):
    m=1.8
    system=cont2discrete((np.array([[0.,1.],[-4/m,-.6/m]]),np.array([[0.],[1/m]]),
                          np.eye(2),np.zeros((2,1))),.02)
    return dlsim(system,u,x0=[0.,0.])[1]*1000


def trace(i):
    return (OUT/f'fresh/preview-c29-{i:03d}/trace.csv').relative_to(ROOT).as_posix()


def decompose(first,second):
    plan=read(OUT/'fresh/plan.json')
    assert not set([first,second]).intersection(read(OUT/'challenge/plan.json')['original_indices'])
    a,b=[plan['cases'][i]['config'] for i in (first,second)]
    assert a['plant']==b['plant'] and a['plant']['mass_kg']==1.8
    assert a['disturbance']==b['disturbance'] and a['disturbance']['start_s']==7.2
    assert (a['conditions'].pop('seed'),b['conditions'].pop('seed'))==(311201,311202)
    assert a==b
    s,t=[series(trace(i))[1] for i in (first,second)]
    assert np.array_equal(s['actual_load_N'],t['actual_load_N'])
    for d in (s,t):
        y=simulate(d['actual_load_N']+d['applied_N'])
        assert max(abs(y[25:,0]-500-d['error_mm'][25:]))<1e-8
        d['velocity_mm_s']=y[:,1]
        assert np.argmax(d['applied_N'][360:]>=5-1e-8)+360==373
    du=s['applied_N']-t['applied_N']
    pieces=[]
    for lo,hi in ((0,360),(360,366),(366,373),(373,600)):
        move=np.zeros_like(du)
        move[lo:hi]=du[lo:hi]
        pieces.append(simulate(move))
    err=s['error_mm']-t['error_mm']
    assert max(abs(sum(pieces)[:,0]-err))<1e-8
    assert max(abs(sum(pieces)[:,1]-(s['velocity_mm_s']-t['velocity_mm_s'])))<1e-8
    integral=.02*(s['error_mm']+t['error_mm'])
    labels=['before_load','before_first_signal','detection_to_limit','after_first_limit']
    parts={label:float(integral[25:]@v[25:,0]) for label,v in zip(labels,pieces)}
    diff=float(integral[25:]@err[25:])
    assert abs(sum(parts.values())-diff)<1e-6
    summary=dict(first=first,second=second,**parts,difference_mm2s=diff)
    print(summary)
    data=[]
    for k in range(325,521):
        row=dict(first=first,second=second,sample=k,time_s=k*.02)
        for d,i in ((s,'first'),(t,'second')):
            for name in ('error_mm','velocity_mm_s','applied_N','estimated_force_N','signed_residual_mm','measurement_m','offset_mm'):
                row[i+'_'+name]=d[name][k]
        for label,v in zip(labels,pieces):
            row[label+'_mm']=v[k,0]
            row[label+'_mm_s']=v[k,1]
        data.append(row)
        if k in (360,373,390,395):
            print(first,k,[(round(d['error_mm'][k],3),round(d['velocity_mm_s'][k],2),round(d['applied_N'][k],3)) for d in (s,t)],
                  [round(v[k,0],3) for v in pieces])
    return summary,data


def main():
    sums,samples=[],[]
    for i,j in ((274,286),(275,287)):
        r,d=decompose(i,j)
        sums.append(r)
        samples+=d
    export(OUT/'heavy-cost-difference.csv',sums)
    export(OUT/'heavy-samples.csv',samples)
    curves('heavy','重质量换噪声  ·  都在 7.46 s 触界，位置最低点相差约 30 mm',
           [(f'1.8 kg   ·   脉宽 {w:.2f} s',[(f'#{j}  通过',trace(j),BASE),(f'#{i}  超标',trace(i),RED)])
            for i,j,w in ((274,286,.60),(275,287,2.4))],(6.9,10.34),
           '两种控制器在这四条输入上动作相同。红线的噪声种子为 311201，灰线为 311202。金色点线为实际扰动。')
    a,b=series(trace(275))[1],series(trace(287))[1]
    fig,(left,right)=plt.subplots(1,2,figsize=(12.1,4.85))
    for ax in left,right:
        axes_style(ax)
        ax.axhline(0,color='#adb8c6',lw=1)
    for d,i,color in [(b,287,BASE),(a,275,RED)]:
        left.plot(d['time_s'],d['velocity_mm_s'],color=color,label=f'#{i}',lw=2)
        left.plot(7.46,d['velocity_mm_s'][373],'o',color=color)
    left.set(xlim=(7.05,8.45),ylim=(-400,355),xlabel='时间 / s',ylabel='速度 / (mm/s)')
    left.axvline(7.46,ls=':',color=BASE)
    left.axvspan(7.2,7.32,color='#e7eff5')
    left.legend(loc='lower right',frameon=False)
    left.set_title('5 N 触界时的速度  ·  离线重建',loc='left',fontweight='bold')
    data=samples[len(samples)//2:]
    t=[s['time_s'] for s in data]
    for label,name,c in [('before_load','加载前',BASE),('before_first_signal','7.20–7.32 s',RED),
                         ('detection_to_limit','7.32–7.46 s','#a77620'),('after_first_limit','触界以后',ALT)]:
        right.plot(t,[s[label+'_mm'] for s in data],color=c,lw=1.6,label=name)
    right.plot(t,[s['first_error_mm']-s['second_error_mm'] for s in data],color='#192f47',ls='--',lw=2,label='实际差值')
    right.legend(loc='upper left',ncol=3,fontsize=8.3,frameon=False,columnspacing=1.)
    right.set(xlim=(7.05,8.8),ylim=(-105,105),xlabel='时间 / s',ylabel='对位置差值的贡献 / mm')
    right.set_title('按动作时段分解位置差值  ·  #275 减 #287',loc='left',fontweight='bold')
    fig.text(.055,.02,'蓝色带内的测量尚无法反映本次加载。右图固定两条已执行的动作序列，按线性叠加分解，只用于离线解释。',fontsize=9)
    fig.tight_layout(rect=(0,.055,1,1))
    plot(fig,'heavy-history')


if __name__=='__main__':
    main()
