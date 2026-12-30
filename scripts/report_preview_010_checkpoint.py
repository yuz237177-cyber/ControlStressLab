"""Transparent pending-goal checkpoint: completed studies only, no extra simulations."""
import csv,json,math,html,shutil
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from controlstresslab.experiment import atomic_json,sha
ROOT=Path(__file__).resolve().parents[1];BASE=ROOT/'outputs/preview-tenth-second-2026-11-03'
OUT=BASE/'checkpoint-2026-11-03';FIG=ROOT/'docs/design'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def rows(p):
    with p.open(encoding='utf-8') as f:return list(csv.DictReader(f))
def save(fig,name):
    fig.tight_layout()
    for ext in ('png','svg'):
        p=OUT/f'{name}.{ext}';fig.savefig(p,dpi=170,bbox_inches='tight');shutil.copyfile(p,FIG/f'preview-010-checkpoint-{name}.{ext}')
    plt.close(fig)
def raw(r):return rows(BASE/r['trace_file'])
def arr(rs,key):return np.array([float(r[key]) for r in rs])
def main():
    if OUT.exists():raise FileExistsError(OUT)
    OUT.mkdir();FIG.mkdir(exist_ok=True)
    plt.rcParams.update({'font.family':['Microsoft YaHei','DejaVu Sans'],'font.size':10,'axes.spines.top':False,'axes.spines.right':False})
    stages=[];source=[]
    for p in sorted(BASE.rglob('results.json')):
        folder=p.parent
        if not (folder/'summary.json').exists():continue
        rs=read(p);plan=read(folder/'plan.json');assert len(rs)==plan['expected_runs']
        receipt=folder/'independent-raw-audit.json';audit=read(receipt) if receipt.exists() else None
        stages.append(dict(stage=folder.relative_to(BASE).as_posix(),runs=len(rs),summary=read(folder/'summary.json'),
            audited=bool(audit and audit['passed']),audit_records=audit['records'] if audit else 0,results_sha256=sha(p)))
        source.extend((p,folder/'summary.json',folder/'plan.json'))
        if receipt.exists():source.append(receipt)
    validation=[read(BASE/p/'summary.json') for p in ('validation','validation-r2')]
    assert all(v['preview_passes']<v['preview_cases'] for v in validation),'Use qualified final report once goal is achieved'
    total=sum(s['runs'] for s in stages);audited=sum(s['audit_records'] for s in stages)
    atomic_json(OUT/'evidence-index.json',dict(goal_achieved=False,status='development_pending_strict_validation',research_trajectories=total,
        independently_audited_trajectories=audited,development_unique_inputs=424,third_fresh_inputs_generated=(BASE/'validation-r3').exists(),
        stages=stages,source_sha256={p.relative_to(ROOT).as_posix():sha(p) for p in source}))
    fig,ax=plt.subplots(figsize=(9,4.5));x=np.arange(2);counts=[v['preview_passes'] for v in validation]
    ax.bar(x,counts,color='#3179c4',label='全部门槛通过');ax.bar(x,[172-v for v in counts],bottom=counts,color='#df7162',label='未通过')
    for i,v in enumerate(validation):ax.text(i,82,f"{counts[i]}/172\n最坏 NRMSE {v['preview_worst_nrmse']*100:.3f}%\n最坏动作 {v['preview_worst_variation']:.3f}/s",ha='center',color='white',fontweight='bold')
    ax.set(xticks=x,xticklabels=['第一次冻结验收','第二次冻结验收'],ylabel='工况数',ylim=(0,185),title='两次全新输入验收均未全部通过；两批输入不同，不能当成配对性能排名')
    ax.legend(loc='upper center',ncol=2);save(fig,'frozen-checks')
    fig,ax=plt.subplots(figsize=(11,5));labels=[];xs=[];ys=[];colors=[]
    for s in stages:
        if not s['stage'].endswith('screening'):continue
        for c in s['summary'].get('candidates',[]):
            labels.append(s['stage'].split('/')[0]);xs.append(c['worst_nrmse']*100);ys.append(c['worst_variation']);colors.append(c['passes']/c['cases'])
    sc=ax.scatter(xs,ys,c=colors,vmin=0,vmax=1,cmap='viridis',s=45,alpha=.8)
    ax.axvline(5,color='#d35050',ls='--');ax.axhline(2,color='#d35050',ls='--');ax.set(xlabel='候选最坏 NRMSE (%)',ylabel='候选最坏动作变化率 (/s)',title='各轮筛选的误差与动作取舍；各轮筛选范围不同，保留全部失败')
    ax.set_ylim(0,max(5,min(18,max(ys)+.3)));fig.colorbar(sc,ax=ax,label='该轮筛选通过比例');save(fig,'screening-tradeoffs')
    fig,ax=plt.subplots(figsize=(11,5));phase=[];passing=[];worst=[]
    for s in stages:
        if not s['stage'].endswith('full'):continue
        for c in s['summary'].get('candidates',[]):
            if c['cases']<252:continue
            phase.append(s['stage'].split('/')[0]+f" c{c['candidate_id']}");passing.append(c['passes']/c['cases']*100);worst.append(c['worst_nrmse']*100)
    ax.scatter(np.arange(len(phase)),worst,c=passing,cmap='viridis',vmin=0,vmax=100,s=45);ax.axhline(5,color='#d35050',ls='--')
    ax.set(xticks=np.arange(len(phase)),xticklabels=phase,ylabel='最坏NRMSE (%)',title='完整开发结果仍须经过新的冻结验收；旧252与新424范围有区别')
    ax.tick_params(axis='x',rotation=65,labelsize=7);save(fig,'development-gates')
    rs=read(BASE/'validation-r2/results.json');critical=[]
    for index,title in ((92,'重对象负向脉冲：检测与恢复偏慢'),(139,'轻对象负向脉冲：误差通过，动作超标')):
        r=next(v for v in rs if v['method']=='preview' and v['case_index']==index);data=raw(r);log=rows((BASE/r['trace_file']).parent/'observer.csv');t=arr(data,'time_s')
        fig,axes=plt.subplots(3,1,figsize=(11,8),sharex=True)
        axes[0].plot(t,arr(data,'reference'),'k--',lw=1,label='原参考');axes[0].plot(t,arr(data,'output'),lw=2,label='真实仿真输出')
        axes[0].plot(t[:-1],arr(log,'estimated_output'),alpha=.7,label='控制器估计');axes[0].set_ylabel('位置 (m)');axes[0].legend(ncol=3)
        axes[1].plot(t,arr(data,'disturbance'),label='实际扰动（仅事后诊断）');axes[1].plot(t[:-1],arr(log,'estimated_disturbance'),label='估计扰动');axes[1].set_ylabel('力 (N)');axes[1].legend(ncol=2)
        axes[2].plot(t[:-1],arr(data[:-1],'applied_input'),lw=1.4,label='实际执行输入');axes[2].axhline(5,color='gray',ls='--');axes[2].axhline(-5,color='gray',ls='--')
        axes[2].set(xlabel='时间 (s)',ylabel='输入 (N)');axes[0].set_title(f"{title} | NRMSE {r['nrmse']*100:.3f}% | 动作 {r['input_variation_rate']:.3f}/s")
        for a in axes:a.grid(alpha=.2)
        save(fig,f'failure-{index}');critical.append(r)
    r=critical[0];data=raw(r);c=read((BASE/r['trace_file']).parent/'config.json');start=c['disturbance']['start_s'];end=start+c['disturbance']['pulse_width_s']
    edges=[.5,1.2,start,end,min(12,end+1.5),12];energy=[]
    for a,b in zip(edges,edges[1:]):energy.append(math.fsum((float(v['reference'])-float(v['output']))**2*float(v['interval_s']) for v in data if a-1e-12<=float(v['time_s'])<b-1e-12))
    fig,ax=plt.subplots(figsize=(9,4.5));names=['起步','扰动前','扰动持续','移除后1.5秒','其余尾段'];ax.bar(names,np.array(energy)/(11.5*.5**2),color='#3179c4')
    ax.axhline(.05**2,color='#d35050',ls='--',label='全窗允许的NRMSE²预算（总和）');ax.set(ylabel='各段对全窗NRMSE²的贡献',title='第二次验收最坏工况：起步与负载初期占用主要误差预算');ax.legend();save(fig,'error-budget')
    cases=sum((read(BASE/p/'plan.json')['cases'] for p in ('development','validation','validation-r2')),[])
    fig,ax=plt.subplots(figsize=(9,5));sc=ax.scatter([c['config']['plant']['mass_kg'] for c in cases],[c['config']['disturbance']['amplitude'] for c in cases],
        c=[c['config']['conditions']['measurement_delay_s'] for c in cases],cmap='plasma',s=22,alpha=.7)
    ax.set(xlabel='质量 (kg)',ylabel='扰动幅值 (N)',title='424个已观察开发输入：含原开发和两次验收暴露的输入');fig.colorbar(sc,ax=ax,label='测量延迟 (s)');save(fig,'observed-coverage')
    long=read(BASE/'long-r2/results.json');r=max(long,key=lambda r:r['tail_max_error']);data=raw(r);mask=arr(data,'time_s')>=110
    fig,ax=plt.subplots(figsize=(9,4.5));ax.plot(arr(data,'time_s')[mask],arr(data,'output')[mask]-.5,lw=2)
    ax.axhline(.004,color='gray',ls='--',label='内部偏置0.004m');ax.axhline(0,color='k',lw=.8);ax.set(xlabel='时间 (s)',ylabel='原参考下的残余偏差 (m)',title='第二次方案长时恢复：4mm偏置计入原参考误差，不能声称零静差');ax.legend();save(fig,'long-bias')
    figures=sorted(p.name for p in OUT.glob('*.png'))
    table=''.join(f"<tr><td>{html.escape(s['stage'])}</td><td>{s['runs']}</td><td>{'已复核' if s['audited'] else '待复核'}</td><td><a href='../{s['stage']}/summary.json'>结果</a> · <a href='../{s['stage']}/results.json'>全部轨迹索引</a></td></tr>" for s in stages)
    content=f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>0.10秒严格5%研究检查点</title><style>body{{max-width:1150px;margin:36px auto;font:17px/1.7 "Microsoft YaHei",sans-serif;color:#213040}}h1{{color:#a43a31}}img{{width:100%;margin:18px 0}}table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #cdd5df;padding:8px}}code{{font-size:14px}}</style><h1>5%目标尚未达成</h1><p>保持最大测量延迟0.10秒、限幅5N、原噪声扰动及0.5–12秒评分。每个工况还须满足动作2/s、截断饱和占比0.1及求解成功/残差门槛。</p><p>本检查点收录{total}条已完成研究轨迹，其中{audited}条已做独立原始数据复核。正在执行的阶段不计入此不可变检查点。两次全新验收分别170/172、168/172；第三批新输入尚未用于调参。424个已观察输入均属开发数据。重复运行次数不是独立工况数，也不是失效概率估计。</p><p>独立复核检查物理推进、噪声/延迟、指标、模型辨识、估计与固定帧优化；数据真实一致不代表控制器通过。这里均为合成模型仿真，没有硬件实测或全域稳定证明。<a href="evidence-index.json">证据及源文件哈希索引</a></p><table><tr><th>阶段</th><th>轨迹数</th><th>独立复核</th><th>原始结果</th></tr>{table}</table>'''+''.join(f'<figure><img src="{p}"><figcaption>{p} · <a href="{p[:-4]}.svg">SVG</a></figcaption></figure>' for p in figures)+'</html>'
    (OUT/'report.html').write_text(content,encoding='utf-8');print(json.dumps(dict(research_runs=total,audited_runs=audited,figures=len(figures),report=str(OUT/'report.html')),ensure_ascii=False),flush=True)
if __name__=='__main__':main()
