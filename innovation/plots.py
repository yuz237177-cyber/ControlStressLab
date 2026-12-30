"""Figures for the paired replay, after-verification accounting and repeated trials."""
from lab_io import OUT, ROOT, read, rows, check, require_frozen
from diagnose_replay import decompose
import numpy as np
import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt
from matplotlib.ticker import NullLocator

F=OUT/'fresh'
NOISE=ROOT/'outputs/log-replay-noise-02'
DEST=ROOT/'docs/design'
INK='#142F40'
SOFT='#536B7A'
TEAL='#007B70'
BLUE='#3173A8'
RUST='#C94F25'
VIOLET='#875191'
LIGHT='#DCE7EB'
plt.rcParams.update({'font.family':['Microsoft YaHei','DejaVu Sans'],'font.size':10,
  'text.color':INK,'axes.labelcolor':SOFT,'axes.titlecolor':INK,'axes.titleweight':'bold',
  'axes.spines.top':False,'axes.spines.right':False,'axes.spines.left':False,
  'axes.edgecolor':LIGHT,'xtick.color':SOFT,'ytick.color':SOFT,
  'axes.unicode_minus':False,'svg.hashsalt':'control-log','svg.fonttype':'path'})
LABEL={'PI':'PI','PID_aw':'预测补偿 PID','TwoDOF_PID':'双自由度 PID','LADRC':'LADRC'}
ORDER=['PID_aw__PI','PI__PID_aw','PID_aw__LADRC','LADRC__PID_aw',
       'PID_aw__TwoDOF_PID','TwoDOF_PID__PID_aw']


def title(route):
    return ' → '.join(LABEL[s] for s in route.split('__'))


def layout(number,head,note,height=5.15):
    fig=plt.figure(figsize=(11,height),facecolor='white')
    fig.text(.04,.935,'CONTROLSTRESSLAB     /     '+number,weight='bold',color=TEAL,fontsize=9)
    fig.text(.04,.85,head,weight='bold',fontsize=16)
    fig.text(.04,.043,note,color=SOFT,fontsize=9.5)
    return fig


def style(ax,axis='y'):
    ax.tick_params(length=0,pad=7)
    ax.set_axisbelow(True)
    ax.grid(axis=axis,lw=.8,color=LIGHT)


def save(fig,name):
    for ext in ('png','svg'):
        path=DEST/('log-replay-01-'+name+'.'+ext)
        fig.savefig(path,dpi=155,metadata={'Date':None} if ext=='svg' else {})
        print(path.name)
    plt.close(fig)


def routes():
    data={r['value']:r for r in rows(F/'subgroups.csv') if r['by']=='route'}
    fig=layout('01    /    配对重演','预测误差随控制器的替换方向改变',
               '同噪声复验   ·   每个方向 240 条   ·   横轴为测量预测误差的均方根，单位 mm，采用对数刻度')
    ax=fig.add_axes([.265,.17,.665,.52])
    ax.set_xscale('log')
    ax.set_xlim(.05,235)
    ax.set_xticks([.1,.3,1,3,10,30,100],['0.1','0.3','1','3','10','30','100'])
    ax.xaxis.set_minor_locator(NullLocator())
    style(ax,'x')
    ax.set_ylim(-.55,5.55)
    ax.set_yticks(range(6),[title(k) for k in ORDER[::-1]])
    for i,key in enumerate(ORDER[::-1]):
        l,m,h=[float(data[key]['fit_'+k]) for k in ('median','p90','max')]
        ax.plot([l,h],[i,i],lw=2.4,color='#B4C9D4')
        ax.text(h*1.14,i,f'{h:.2f}',va='center',color=RUST,fontsize=9)
        for x,mark,color,tag in zip((l,m,h),'osD',(TEAL,BLUE,RUST),('中位数','第 90 百分位','最大值')):
            ax.scatter(x,i,s=50,color=color,marker=mark,zorder=4,label=tag if i==0 else None)
    ax.legend(loc='lower left',bbox_to_anchor=(-.35,1.02),frameon=False,ncol=3)
    save(fig,'routes')


def feedback():
    fig=layout('02    /    复验后诊断','同一个工况，双向替换时反馈怎样改变偏差？',
               '新输入 #221   ·   固定延迟 100 ms   ·   模型项与反馈项逐拍相加得到总偏差，两项的均方根不能直接相加。',6.7)
    cases={r['route']:r for r in rows(F/'pairs.csv') if r['index']=='221'}
    groups={r['route']:r for r in rows(F/'diagnosis.csv') if r['index']=='221'}
    for j,key in enumerate(ORDER[:2]):
        ax=fig.add_axes([.1,.49-.34*j,.85,.24])
        style(ax)
        r=cases[key]
        load=lambda col: np.loadtxt(F/'signals'/(r[col]+'-221.csv'),delimiter=',',skiprows=1)
        with np.load(F/'predictions'/r['prediction']) as data:
            y=data[r['target']][3]
        parts,_=decompose(load('source'),load('target'),y,float(r['mass']),int(r['delay']))
        ax.axhline(0,lw=1,color='#78909D')
        for z,tag,c,ls,w in zip(parts,('模型项','反馈项','总偏差'),(BLUE,RUST,TEAL),('-', '--','-'),(1.45,1.55,1.95)):
            ax.plot(np.arange(60,600)/50,z[60:],label=tag,color=c,ls=ls,lw=w)
        ax.set_xticks([1.2,2,4,6,8,10,12],['1.2','2','4','6','8','10','12'])
        ax.set_xlim(1.2,12)
        ax.set_ylabel('偏差  /  mm')
        ax.set_title(title(key),loc='left',fontsize=11,pad=8)
        v=groups[key]
        ax.set_title('模型项 RMS  %.2f mm     总 RMS  %.2f mm'%(float(v['model_mm']),float(v['total_mm'])),
            loc='right',color=SOFT,weight='normal',fontsize=10,pad=8)
        if j==0:
            ax.legend(ncols=3,loc='lower right',bbox_to_anchor=(1,1.29),frameon=False,borderaxespad=0)
        else:
            ax.set_xlabel('时间  /  s')
    save(fig,'feedback')


def budget():
    items=rows(F/'budget.csv')
    fig=layout('03    /    复验预算','同一份预算，哪些预测更值得复验？',
               '各方向独立排序后等权汇总   ·   随机抽取使用精确期望   ·   已知答案的排序只表示事后上限。')
    keys=[('sensitivity_mm','闭环敏感度',TEAL,'o'),('change_N','实控力变化',BLUE,'s'),
          ('mass_width_kg','质量范围',VIOLET,'D'),('random','随机抽取',RUST,'v'),('oracle','已知答案',SOFT,'+')]
    for j,(col,name) in enumerate([('top10_recall','最差一成的检出率  /  %'),('remaining_mean_mm','剩余预测的平均 RMS  /  mm')]):
        ax=fig.add_axes([.08+.49*j,.20,.37,.42])
        style(ax)
        for key,label,c,mark in keys:
            values=[r for r in items if r['score']==key]
            ax.plot([int(r['pct']) for r in values],[float(r[col])*(1 if j else 100) for r in values],
                 marker=mark,label=label,color=c,lw=2.7 if key=='sensitivity_mm' else 1.4,ms=7,
                 ls='--' if key in ('oracle','random') else '-')
        ax.set_title(name,loc='left',fontsize=11,pad=12)
        ax.set_ylim((.6,3.1) if j else (0,106))
        ax.set_xticks([10,20,40],['10%','20%','40%'])
        ax.set_xlabel('各方向的复验比例')
        if j==0:
            fig.legend(*ax.get_legend_handles_labels(),loc='center left',bbox_to_anchor=(.035,.765),ncols=5,frameon=False)
    save(fig,'budget')


def noise():
    routes={r['route']:r for r in rows(NOISE/'routes.csv')}
    fig=layout('04    /    重复噪声','扣除重复波动后，六个方向的均值都更接近独立参照',
        '各方向 240 条   ·   参照来自另外四次复验，仍有抽样波动。单条校正值可以为负，按原值汇总。')
    ax=fig.add_axes([.26,.17,.68,.52])
    style(ax,'x')
    y=np.arange(6)
    ax.set_yticks(y,[title(k) for k in ORDER[::-1]])
    for i,(key,tag,col) in enumerate([('sensor_raw_aggregate_gap','原始均值与参照的绝对差',BLUE),
                                      ('sensor_corrected_aggregate_gap','校正均值与参照的绝对差',TEAL)]):
        vals=[float(routes[k][key]) for k in ORDER[::-1]]
        bars=ax.barh(y+.17-.34*i,vals,height=.29,label=tag,color=col)
        ax.bar_label(bars,fmt='%.2f',padding=4,fontsize=8.5,color=col)
    ax.set_xlim(0,61)
    ax.set_ylim(-.6,5.6)
    ax.set_xticks([0,10,20,30,40,50,60],['0','10','20','30','40','50','60 mm²'])
    ax.legend(loc='lower left',bbox_to_anchor=(-.34,1.02),frameon=False,ncol=2)
    save(fig,'noise')


def compatibility():
    path=ROOT/'outputs/log-compatibility-03'
    assert read(path/'independent-check.json')['passed']
    pairs=rows(path/'pairs.csv')
    fig=layout('05    /    工况一致性','负载变化 0.02 N 时，240 对中有 36 对未能检出',
               '同一列位置对应相同分层与重复编号，按每行 40 条从左至右排列。编号 = 延迟拍数 × 40 + 行内编号。',6.7)
    for j,stage in enumerate(('match','shift02')):
        data=[v for v in pairs if v['stage']==stage]
        ax=fig.add_axes([.11,.535-.34*j,.84,.19])
        for fail,label,c,marker in [('0','判断正确',TEAL,'s'),('1','误报或漏检',RUST,'X')]:
            idx=np.array([int(v['index']) for v in data if v['incorrect']==fail])
            ax.scatter(idx%40,idx//40,s=80,c=c,marker=marker,label=label)
        ax.set_xlim(-.8,39.8)
        ax.set_ylim(5.6,-.6)
        ax.set_ylabel('延迟  /  ms')
        ax.set_yticks(range(6),[str(t*20) for t in range(6)])
        ticks=[0,5,10,15,20,25,30,35,39]
        ax.set_xticks(ticks,[str(t) for t in ticks])
        ax.tick_params(length=0)
        for pos in (9.5,19.5,29.5):
            ax.axvline(pos,color=LIGHT,lw=1)
        if not j:
            ax.legend(loc='lower right',bbox_to_anchor=(1,1.16),ncols=2,frameon=False)
            ax.set_title('负载不变    /    误报 1 条   #203',loc='left',fontsize=11,pad=9)
        else:
            ax.set_title('幅值变化 0.02 N    /    识别 204 条，漏检 36 条',loc='left',fontsize=11,pad=9)
    fig.text(.11,.095,'幅值变化 0.10 N 和 0.50 N 的两组各检出 240 / 240。',color=TEAL,weight='bold')
    save(fig,'compatibility')


if __name__=='__main__':
    require_frozen()
    check(read(F/'scored.json')['files'])
    assert read(NOISE/'independent-check.json')['passed']
    routes()
    feedback()
    budget()
    noise()
    compatibility()
