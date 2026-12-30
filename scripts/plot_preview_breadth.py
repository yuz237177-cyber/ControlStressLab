"""Portable PNG/SVG charts for the registered breadth study."""
import argparse
from statistics import median,fmean
import numpy as np
from matplotlib.colors import TwoSlopeNorm
from diagnose_preview_release import plt, DESIGN
from measure_preview_breadth import OUT, PHASES, PREVIEW, METHODS, metrics, rows, load, physical, OLD

BLUE, ORANGE, INK, GREEN = '#255e91', '#bc4729', '#183a52','#008373'
COLORS = (BLUE,ORANGE)
TITLES = {
    'coverage':'覆盖范围与历史样本',
    'controllers':'六种控制器的跟踪与抗扰表现',
    'grid':'延迟、质量与扰动方向',
    'edges':'估计质量改变了控制分支',
    'dose':'负载幅值、起点与脉宽',
    'residual':'为什么弱负载会反复触发上调？',
    'noise':'同一物理工况更换八条噪声',
    'factor':'相同输入下三个改动的作用',
    'detail-588':'轻质量弱负载的反复上调',
    'detail-644':'重质量满幅扰动的早期动作',
    'recovery':'长时恢复与动作代价',
}


def save(fig,name,subtitle,foot):
    fig.set_facecolor('white')
    fig.suptitle(TITLES[name],fontsize=17,weight='bold',x=.065,y=.974,ha='left',color=INK)
    fig.text(.065,.892,subtitle,fontsize=10.5,color='#465e71')
    fig.text(.065,.022,foot,fontsize=9.3,color='#465e71')
    for ext in ('svg','png'):
        fig.savefig(DESIGN/('preview-breadth-09-'+name+'.'+ext),dpi=160,facecolor='white')
    plt.close(fig)


def layout(nrows=1,ncols=2,**kwargs):
    fig,axes=plt.subplots(nrows,ncols,figsize=kwargs.pop('figsize',(12,6.2)),**kwargs)
    fig.subplots_adjust(left=.082,right=.954,top=.79,bottom=.16,wspace=.32,hspace=.47)
    for ax in np.ravel(axes):
        ax.set_axisbelow(True)
        ax.grid(axis='y',color='#dce6e9',lw=.7)
    return fig,axes


def coverage():
    a=rows(OLD/'development-metrics.csv')
    b=[dict(index=c['global_index'],mass=c['config']['plant']['mass_kg'],
            delay=c['config']['conditions']['measurement_delay_s'],
            amplitude=c['config']['disturbance']['amplitude'],start=c['config']['disturbance']['start_s'],
            width=c['config']['disturbance']['pulse_width_s']) for k in PHASES for c in load(OUT/'design.json')['cases'][k]]
    fig,axes=layout(1,2,sharey=True)
    for ax,g,name,col in zip(axes,(a,b),('前八组','第九组'),COLORS):
        gr=set(map(physical,g))
        x,y,z=zip(*[(m,f,d) for m,d,f,s,w in sorted(gr)])
        ax.scatter(x,y,c=col,s=17,alpha=.44,lw=0)
        ax.axvspan(.775,.85,color=GREEN,alpha=.09)
        ax.axvspan(1.45,1.525,color=GREEN,alpha=.09)
        ax.set(xlim=(.44,1.86),ylim=(-2.22,2.22),xlabel='真实质量  /  kg',yticks=[-2,-1,0,1,2])
        ax.set_title(f'{name}    {len(g):,} 条输入  /  {len(gr):,} 种组合',loc='left',fontsize=12,pad=12)
    axes[0].set_ylabel('扰动力  /  N')
    save(fig,'coverage','每点对应一组物理参数。绿色区间标出本轮重点扫描的两个分支边界附近。',
         '仅投影到质量和幅值，多个点可重叠。去重时另计延迟、起点和宽度，无载忽略时刻。合并后 1,644 种物理组合。')


def controllers():
    stats=load(OUT/'results-summary.json')['short']
    fig,axes=layout(1,2,sharey=True)
    fig.subplots_adjust(left=.15,wspace=.14)
    y=np.arange(6)
    for ax,key,scale,label in zip(axes,('median','paired_median_mm'),(100.,1.),
             ('整窗 NRMSE 中位数  /  %','相对无载的 4 s 输出差 RMS 中位数  /  mm')):
        val=[stats[m][key]*scale for m in METHODS]
        ax.barh(y,val,color=['#95abbb']*4+list(COLORS),height=.59)
        ax.set(yticks=y,yticklabels=METHODS,xlim=(0,max(val)*1.23))
        ax.set_title(label,loc='left',fontsize=11,pad=12)
        for i,v in enumerate(val):
            ax.text(v+max(val)*.02,i,f'{v:.2f}',va='center',fontsize=10)
        ax.grid(False)
    axes[0].invert_yaxis()
    save(fig,'controllers','左侧含 670 条短时输入，右侧为其中 404 条与相同质量、延迟和噪声的无载轨迹相减的结果。',
         '前四项为固定预设，不预见阶跃。右侧只作抗扰诊断，较小表示扰动引起的位移较小。逐条门槛仍按外部参考判定。')


def grid():
    data=metrics('grid')
    masses=sorted({r['mass'] for r in data})
    fig,axes=layout(1,2,sharey=True)
    fig.subplots_adjust(left=.1,wspace=.14,right=.884)
    for ax,m in zip(axes,PREVIEW):
        matrix=np.array([[max(100*v['nrmse'] for v in data if v['mass']==x and v['method']==m and round(v['delay']*50)==d)
                          for d in range(6)] for x in masses])
        vmax=max(5.7,max(100*v['nrmse'] for v in data))
        mesh=ax.imshow(matrix,cmap='RdYlBu_r',norm=TwoSlopeNorm(5,2,vmax),aspect='auto')
        ax.set(yticks=range(7),yticklabels=[f'{x:g}' for x in masses],xticks=range(6),xticklabels=range(0,120,20),xlabel='测量延迟  /  ms')
        ax.set_title(m,loc='left',fontsize=13,pad=12)
        for (i,j),value in np.ndenumerate(matrix):
            ax.text(j,i,f'{value:.2f}',va='center',ha='center',color='white' if value<3.2 or value>5.35 else INK,fontsize=10)
        ax.grid(False)
    axes[0].set_ylabel('真实质量  /  kg')
    fig.colorbar(mesh,cax=fig.add_axes([.91,.16,.012,.63]),label='最坏误差  /  %')
    save(fig,'grid','每格为 7 种扰动力下最坏的 NRMSE，起点 6.0 s，宽度 1.2 s，固定同一条噪声。',
         '左、右各 294 条。颜色以 5% 为分界，判定使用原始值。只有最大延迟的控制分支允许产生差异。')


def edges():
    data=metrics('edges')
    fig,axes=layout(1,2)
    fig.subplots_adjust(bottom=.215,wspace=.24)
    for ax,amp,low in zip(axes,(-.55,-2.),(True,False)):
        g=[v for v in data if v['amplitude']==amp and (v['mass']<1)==low]
        masses=sorted({v['mass'] for v in g})
        x=np.arange(5)
        ax.axvspan(-.4 if low else 2.5,2.5 if low else 4.4,color=GREEN,alpha=.07)
        for m,col in zip(PREVIEW,COLORS):
            for j,seed in enumerate((331201,331202)):
                s=sorted((v for v in g if v['method']==m and v['seed']==seed),key=lambda v:v['mass'])
                ax.plot(x,[100*v['nrmse'] for v in s],color=col,ls='--' if j else '-',lw=1.9,marker='s' if j else 'o',
                        ms=5,label=m if not j else None)
        ax.set(xticks=x,xticklabels=[f"{w:g}\n{v['estimate']:.3f}" for w,v in zip(masses,s)],xlim=(-.4,4.4),
               ylim=(1.15,6.12),xlabel='上排为真实质量，下排为估计质量  /  kg')
        ax.tick_params(axis='x',labelsize=9)
        ax.axhline(5,color=INK,ls=':',lw=1.2)
        ax.set_title(f"{'轻' if low else '重'}质量边界    {amp:g} N",loc='left',fontsize=12,pad=12)
        ax.legend(frameon=False,ncol=2,loc='lower left' if not low else 'center right')
    axes[0].set_ylabel('NRMSE  /  %')
    save(fig,'edges','实线和虚线分别使用种子 331201、331202。浅绿色表示 C14546 进入了附加分支。虚点线为 5%。',
         '每次仅改变真实质量，起点 6.2 s，脉宽 2.2 s。图示两种出现失败的负载，正向和无载对照另见逐条记录。')


def noise():
    g=metrics('noise')
    fig,axes=layout(1,3,sharey=True)
    fig.subplots_adjust(wspace=.14)
    for ax,mass in zip(axes,(.5,.725,1.8)):
        for j,(method,col) in enumerate(zip(PREVIEW,COLORS)):
            for k,amp in enumerate((-2.,-.55,0.,2.)):
                v=[100*x['nrmse'] for x in g if x['mass']==mass and x['amplitude']==amp and x['method']==method]
                x=k-.16+j*.32
                ax.scatter(np.linspace(x-.08,x+.08,8),v,color=col,s=19,alpha=.80,label=method if not k else None)
                ax.plot([x-.12,x+.12],[median(v)]*2,lw=2,c=col)
        ax.set(ylim=(1.5,5.9),xlim=(-.5,3.5),xticks=range(4),xticklabels=['-2','-0.55','0','+2'],xlabel='扰动力  /  N')
        ax.set_title(f'{mass:g} kg',loc='left',fontsize=12,pad=10)
        ax.axhline(5,ls=':',lw=1.3,color=INK)
    axes[0].legend(loc='upper center',ncol=2,frameon=False,fontsize=9)
    axes[0].set_ylabel('NRMSE  /  %')
    save(fig,'noise','固定延迟 100 ms、起点 6.8 s、宽度 2.0 s。横线为中位数，点为 8 条相同配对噪声的结果。',
         '虚点线为 5%。每种方法共 96 条，两种方法逐条配对。相同噪声可以让两条不同的控制路径同时暴露问题。')


def factor():
    g=rows(OUT/'factor-by-group.csv')
    fig,axes=layout(1,2,sharey=True)
    fig.subplots_adjust(wspace=.14)
    for ax,side in zip(axes,('L','H')):
        for j,(name,text,col) in enumerate(zip(('prior','reserve','boost'),('先验保护','附加预留','45 mm 上调'),(BLUE,GREEN,ORANGE))):
            v=[float(r['mean_pp']) for r in g if r['side']==side and r['effect']==name]
            ax.bar(np.arange(4)+(j-1)*.235,v,width=.214,color=col,label=text)
        ax.axhline(0,lw=.8,c=INK)
        ax.set(xticks=range(4),xticklabels=['-2','-0.55','0','+2'],xlabel='扰动力  /  N',ylim=(-.32,2.93))
        ax.set_title('轻质量分支' if side=='L' else '重质量分支',loc='left',fontsize=12,pad=10)
    axes[1].legend(frameon=False,loc='upper right')
    axes[0].set_ylabel('NRMSE 平均变化  /  百分点')
    save(fig,'factor','成对比较一个改动开启和关闭的误差，其他两个改动的四种组合等权平均。正值表示误差升高。',
         '复用 24 条输入。每档幅值轻质量 4 条、重质量 2 条。完整交互项保存在 factor-contrasts.csv，不据此选拔新控制器。')


def detail(idx):
    data=rows(OUT/'failure-details'/f'{idx:03d}.csv')
    vec=lambda name: np.array([float(r[name]) for r in data])
    t=vec('time_s')
    fig,axes=layout(3,1,figsize=(12,8.7),sharex=True)
    fig.subplots_adjust(left=.115,right=.965,hspace=.16,bottom=.122,top=.843)
    for ax,k,label in zip(axes,('e','u','est'),('位置偏差 / mm','实控力 / N','估计扰动力 / N')):
        for m,col in zip(('34','14546'),COLORS):
            ax.plot(t,vec(k+m+('_mm' if k=='e' else '_N')),label='C'+m,color=col,lw=1.85)
        ax.axvspan(6.8,8.8,alpha=.08,color=GREEN)
        ax.axvline(6.92,ls=':',lw=1.1,color=INK)
        ax.axhline(0.,color='#b3c2cd',lw=.7)
        ax.set_ylabel(label)
    if idx==588:
        axes[0].fill_between(t,0,vec('boost_mm'),color=ORANGE,alpha=.11,label='额外上调量')
    axes[2].step(t,vec('disturbance'),where='post',lw=1.3,ls='--',color=INK,label='真实负载（仅诊断）')
    axes[0].legend(ncol=3,frameon=False,loc='upper left',fontsize=9)
    axes[2].legend(loc='lower right',frameon=False,fontsize=9)
    axes[-1].set(xlim=(6.3,9.4) if idx==588 else (6.42,7.72),xlabel='仿真时间  /  s')
    save(fig,'detail-'+str(idx),f"#{idx}     "+('0.5 kg    −0.55 N' if idx==588 else '1.8 kg    −2 N')+
         '     100 ms 延迟    噪声 331307    浅绿色为加载期，虚点线为首个可能反映扰动的测量。',
         '位置偏差取真实输出减外部参考。控制器仅使用已到达的测量，图中的真实负载来自离线复盘。')


def dose():
    g=metrics('dose')
    fig,axes=layout(1,3,sharey=True)
    fig.subplots_adjust(wspace=.12,left=.08,right=.91,bottom=.16)
    for j,(ax,width) in enumerate(zip(axes,(.6,1.5,2.4))):
        data=[]
        flags=[]
        for amp in (-.3,-.55,-.75,-.95,-2.):
            values=[]
            bad=[]
            for s in (1.2,3.6,5.6,6.4,7.2,7.8):
                sub=[r for r in g if (r['amplitude'],r['start'],r['width'])==(amp,s,width)]
                assert len(sub)==4
                values.append(fmean(r['nrmse']*100 for r in sub if r['method']=='C14546')-
                              fmean(r['nrmse']*100 for r in sub if r['method']=='C34'))
                bad.append(any(not r['passed'] and r['method']=='C14546' for r in sub))
            data.append(values)
            flags.append(bad)
        heat=ax.imshow(data,cmap='RdBu_r',norm=TwoSlopeNorm(0,-1,4),aspect='auto')
        for (r,c),v in np.ndenumerate(data):
            ax.text(c,r,f'{v:.1f}'+('*' if flags[r][c] else ''),ha='center',va='center',fontsize=8.3,
                    color='white' if v>2.45 or v<-.56 else INK)
        ax.set(xticks=range(6),xticklabels=[1.2,3.6,5.6,6.4,7.2,7.8],yticks=range(5),
               yticklabels=['-0.3','-0.55','-0.75','-0.95','-2'],xlabel='加载时刻  /  s')
        ax.set_title(f'脉宽 {width:g} s',loc='left',pad=12,fontsize=12)
        ax.grid(False)
    axes[0].set_ylabel('扰动力  /  N')
    fig.colorbar(heat,cax=fig.add_axes([.926,.16,.01,.63]),label='百分点',extend='both')
    save(fig,'dose','每格为 C14546 相对 C34 的 NRMSE 变化，等权平均 0.5 与 0.725 kg 两条。红色表示误差升高。',
         '星号表示至少一条 C14546 未通过。延迟 100 ms，固定种子 331101。颜色取值限制在 −1 至 4 个百分点，标注为实际均值。')


def residual():
    fig,axes=layout(3,2,figsize=(12,8.7),sharex=True,sharey='row')
    fig.subplots_adjust(left=.105,right=.97,top=.797,bottom=.12,wspace=.08,hspace=.21)
    for j,idx in enumerate((402,456)):
        g=rows(OUT/f'residual-{idx:03d}.csv')
        vec=lambda key:np.array([float(v[key]) for v in g])
        t=vec('time_s')
        for ax in axes[:,j]:
            ax.axvspan(5.6,8,color=GREEN,alpha=.08)
            ax.axhline(0,lw=.85,c=INK)
        axes[0,j].plot(t,vec('measurement_error_mm'),lw=1.2,color=BLUE,label='已到达测量与外部目标之差')
        axes[0,j].plot(t,vec('target_mm')-500,color=ORANGE,lw=1.7,label='内部目标与外部目标之差')
        axes[1,j].plot(t,vec('residual_mm'),lw=1.4,color=GREEN,label='测量减无扰动预测')
        axes[1,j].axhline(-10,lw=1.55,ls='--',color=ORANGE,label='触发阈值 −10 mm')
        axes[2,j].step(t,vec('boost_mm'),where='post',color=ORANGE,lw=2.)
        axes[2,j].fill_between(t,vec('boost_mm'),color=ORANGE,alpha=.12,step='post')
        title='−0.30 N    连续上调 129 拍' if j==0 else '−0.95 N    连续上调 10 拍'
        axes[0,j].set_title(f'#{idx}    '+title,loc='left',fontsize=12,pad=9)
        axes[2,j].set(xlabel='仿真时间  /  s',xlim=(5.83,8.8),ylim=(-4,55),yticks=(0,15,30,45))
        axes[0,j].set_ylim(-52,98)
    axes[0,0].set_ylabel('相对位置  /  mm')
    axes[1,0].set_ylabel('预测残差  /  mm')
    axes[2,0].set_ylabel('额外上调  /  mm')
    axes[0,1].legend(frameon=False,loc='upper right',fontsize=9)
    axes[1,0].legend(frameon=False,loc='lower right',fontsize=9)
    axes[2,0].text(6.2,21,'119 拍已到达测量 ≥ 外部目标',fontsize=10)
    axes[2,1].text(6.21,21,'6.08 s 已满足连续 10 拍的确认条件',fontsize=10)
    save(fig,'residual','同为 C14546，0.5 kg，延迟 100 ms，5.6 s 加载，8.0 s 撤载，种子 331101。仅改变幅值。',
         '上调还取决于确认状态和时间窗。图中负残差可与位置高于目标同时发生。绿色底纹为加载期，图从 5.88 s 决策附近开始。')


def recovery():
    g=load(OUT/'results-summary.json')['recovery']
    fig,axes=layout(1,2,sharey=True)
    fig.subplots_adjust(left=.15,wspace=.14)
    for ax,k,gate,label in zip(axes,('worst_tail','worst_action'),(10.,2.),('末 10 s 最大偏差  /  mm','最大动作变化率  /  每秒')):
        vals=[g[m]['worst' if k=='worst_tail' else k] for m in METHODS]
        ax.set_xscale('log')
        ax.axvline(gate,color=INK,ls=':',lw=1.4)
        for i,v in enumerate(vals):
            ax.scatter(v,i,color=GREEN if v<=gate else ORANGE,s=62,zorder=3)
            ax.text(v*(1.18 if gate==10 else 1.085),i,f'{v:.3f}',va='center',fontsize=9.5)
        ax.set(yticks=range(6),yticklabels=METHODS,xlim=(min(vals)*.67,max(vals)*(4.5 if gate==10 else 1.8)),ylim=(-.4,5.4))
        ax.set_title(label,loc='left',pad=12,fontsize=11.5)
    axes[0].invert_yaxis()
    save(fig,'recovery','每种方法 12 条 120 s 仿真，横轴采用对数刻度。虚点线分别对应 10 mm 和 2/s，越靠左越好。',
         '两列各取本列的最坏值，可能来自不同轨迹。完整判定还要求请求截断、执行状态与求解记录同时满足门槛。')


def draw(name):
    if name.startswith('detail-'):
        detail(int(name.split('-')[1]))
    else:
        globals()[name]()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('names',nargs='*')
    for name in parser.parse_args().names or TITLES:
        assert name in TITLES
        draw(name)
        print(name,flush=True)
