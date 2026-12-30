"""Collate the four light-arm screens and retain all failures and regressions."""
from statistics import fmean
from pathlib import Path
from diagnose_preview_release import plt, DESIGN, np
from measure_preview_breadth import ROOT, load, rows, sha, table, save

OUT=ROOT/'outputs/preview-response-10'
F=OUT/'screen'
MODES=['C34','C14546','C52','C53','C54','C55']
FIG='preview-response-10-screen'


def compare():
    plan=load(F/'plan.json')
    assert all(sha(ROOT/k)==v for k,v in plan['source_sha256'].items())
    audit=load(F/'independent-raw-audit.json')
    assert audit['passed'] and audit['records']==112 and audit['schedule_steps']==67200
    assert (OUT/'auditor.sha256').read_text().strip()==sha(ROOT/'scripts/audit_preview_response.py')
    assert all(sha(OUT/k)==v for k,v in audit['files_sha256'].items())
    assert all(sha(ROOT/'scripts'/k)==v for k,v in audit['audit_sha256'].items())
    gap=load(OUT/'screen-gap-check.json')
    assert gap['audit_sha256']==sha(F/'independent-raw-audit.json')
    data=[]
    for r in sorted(load(F/'results.json'),key=lambda v:(v['case_index'],v['candidate_id'])):
        b=plan['cases'][r['case_index']]['baseline']
        assert b['input_sha256']==r['input_sha256']
        log=rows((OUT/r['trace_file']).with_name('observer.csv'))
        ticks=[int(v['sample_index']) for v in log if float(v['guard_boost'])]
        m=r['candidate_id']
        assert m!=52 or not ticks
        assert m!=53 or len(ticks)<=1
        assert m!=54 or not ticks or ticks[-1]-ticks[0]<10
        data.append(dict(case=r['case_index'],cohort=b['cohort'],local_index=b['local_index'],
            global_index=b['index'],mass=b['mass'],estimate=b['estimate'],amplitude=b['amplitude'],
            start=b['start'],width=b['width'],seed=b['seed'],input_sha256=b['input_sha256'],
            C34_nrmse=float(b['C34_nrmse']),C14546_nrmse=float(b['C14546_nrmse']),
            C34_passed=b['C34_passed']=='True',C14546_passed=b['C14546_passed']=='True',
            method='C'+str(m),passed=r['passed'],nrmse=r['nrmse'],action=r['input_variation_rate'],
            clip=r['metrics']['saturation_fraction'],bound=r['bound_occupancy'],residual=r['maximum_projected_gradient'],
            boost=len(ticks),first=ticks[0] if ticks else None,last=ticks[-1] if ticks else None,
            change_vs_C34_pp=100*(r['nrmse']-float(b['C34_nrmse'])),
            change_vs_C14546_pp=100*(r['nrmse']-float(b['C14546_nrmse'])),
            trace=r['trace_file'],baseline34=b['C34_trace'],baseline14546=b['C14546_trace']))
    table(OUT/'paired.csv',data)
    table(OUT/'failures.csv',[r for r in data if not r['passed']])
    table(OUT/'regressions.csv',[r for r in data if max(r['change_vs_C34_pp'],r['change_vs_C14546_pp'])>0])
    stats={}
    for m in MODES[2:]:
        g=[r for r in data if r['method']==m]
        assert len(g)==28
        stats[m]=dict(passed=sum(v['passed'] for v in g),worst=max(v['nrmse'] for v in g),
                 mean=fmean(v['nrmse'] for v in g),worst_action=max(v['action'] for v in g),
                 max_clip=max(v['clip'] for v in g),max_bound=max(v['bound'] for v in g),
                 max_boost=max(v['boost'] for v in g),max_residual=max(v['residual'] for v in g),
                 failures=[v['global_index'] for v in g if not v['passed']])
        for name in MODES[:2]:
            stats[m][name]=dict(new=sum(v[name+'_passed'] and not v['passed'] for v in g),
               fixed=sum(not v[name+'_passed'] and v['passed'] for v in g),
               worse=sum(v['nrmse']>v[name+'_nrmse'] for v in g))
        print(m,stats[m]['passed'],stats[m]['failures'],round(100*stats[m]['worst'],6),
              stats[m]['max_boost'],stats[m]['max_clip'],stats[m]['max_bound'])
    save(OUT/'summary.json',stats)
    chart(data)
    files=[F/k for k in ('plan.json','results.json','independent-raw-audit.json','summary.json')]
    files+=[OUT/k for k in ('paired.csv','failures.csv','regressions.csv','summary.json','screen-gap-check.json','auditor.sha256')]
    files+=[ROOT/'scripts'/f for f in ('study_preview_response.py','preview_response_mpc.py',
                         'audit_preview_response.py','report_preview_response.py')]
    files+=[DESIGN/(FIG+'.'+ext) for ext in ('png','svg')]
    files+=[ROOT/'docs/PREVIEW_RESPONSE_10_PROTOCOL.md']
    assert all(v['passed']<28 for v in stats.values())
    save(OUT/'delivery-checks.json',dict(checks_passed=True,performance_passed=False,selected=None,
        validation_generated=False,development_only=True,distinct_short_reused=28,
        observed_unchanged=5950,new_runs=112,source_entries=len(plan['source_sha256']),
        checked_steps=audit['schedule_steps'],files={p.relative_to(ROOT).as_posix():sha(p) for p in files}))


def chart(data):
    fig,ax=plt.subplots(figsize=(12,9))
    fig.subplots_adjust(left=.21,right=.965,top=.855,bottom=.11)
    items=[data[i:i+4] for i in range(0,len(data),4)]
    labels=[]
    for j,g in enumerate(items):
        r=g[0]
        labels.append(f"{r['cohort']} / {r['local_index']}     {float(r['amplitude']):+.2f} N")
        values=[r['C34_nrmse'],r['C14546_nrmse']]+[v['nrmse'] for v in g]
        for i,x in enumerate(values):
            color='#f5c9bc' if x>.05 else '#d4e9e7' if x<=.03 else '#eaf1f6'
            ax.add_patch(plt.Rectangle((i-.49,j-.46),.98,.92,color=color,lw=0))
            ax.text(i,j,f'{x*100:.3f}',ha='center',va='center',fontsize=9.3,
                    color='#922f1b' if x>.05 else '#15394b',weight='bold' if x>.05 else 'normal')
    ax.set(xticks=range(6),xticklabels=['C34','C14546','C52  关闭','C53  单拍','C54  十拍窗','C55  测量退出'],
           yticks=range(28),yticklabels=labels,ylim=(27.5,-.5),xlim=(-.5,5.5))
    ax.xaxis.tick_top()
    ax.tick_params(axis='both',length=0,pad=6)
    ax.spines['left'].set_visible(False)
    ax.spines['bottom'].set_visible(False)
    fig.text(.052,.948,'轻质量路径    /    28 条已见输入的逐条 NRMSE（%）',fontsize=17,weight='bold')
    fig.text(.052,.905,'左侧为组别、组内编号和扰动力。红色表示超过 5%，前两列为存档，后四列为本次实跑。')
    fig.text(.052,.047,'08 使用前八组合并编号，09 使用第九组本地编号。样本侧重已知反例，不能估计总体通过概率。')
    for ext in ('png','svg'):
        fig.savefig(DESIGN/(FIG+'.'+ext),dpi=150,facecolor='white')
    plt.close(fig)


if __name__=='__main__':
    compare()
