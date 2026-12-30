"""Build a standalone paired trace explorer with links to original observations and inputs."""
import csv
from html import escape
import json
from pathlib import Path
from statistics import fmean

from plot_preview_breadth import TITLES
from measure_preview_breadth import OUT, ROOT, PHASES, METHODS, PREVIEW, load, rows, sha, metrics

STAGE_NAMES={'grid':'均衡网格','edges':'质量边界','dose':'负载扫描','noise':'换噪声'}
TEMPLATE=ROOT/'scripts/preview_breadth_report.html'


def pack(r):
    path=OUT/r['trace']
    assert sha(path)==r['trace_sha256']
    with path.open(newline='',encoding='utf-8-sig') as f:
        raw=list(csv.reader(f))
    keys=raw.pop(0)
    assert len(raw)==601
    out,reference,applied=map(keys.index,('output','reference','applied_input'))
    return [[round((float(v[out])-float(v[reference]))*1e5) for v in raw[:-1]],
            [round(1000*float(v[applied])) for v in raw[:-1]]]


def body(s,pairs,all_rows):
    short=s['short']
    trend=s['paired']
    recovery=s['recovery']
    def fmt(r):
        return f"{r['passed']} / {r['n']}"
    def pct(x):
        return f'{x*100:.3f}%'
    def row(vals):
        return '<tr>'+''.join('<td>'+str(x)+'</td>' for x in vals)+'</tr>'
    methods=[]
    for m in METHODS:
        x,y=short[m],recovery[m]
        methods.append(row([m,fmt(x),pct(x['median']),pct(x['worst']),f"{x['paired_median_mm']:.2f}",
            f"{x['worst_action']:.3f}",pct(x['worst_clip']),pct(x['worst_bound']),fmt(y),f"{y['worst']:.3f}"]))
    stages=[]
    for k in PHASES:
        g=s['by_family'][k]
        stages.append(row([STAGE_NAMES[k],g['n'],g['C34_pass'],g['C14546_pass'],pct(g['C34_worst']),
                           pct(g['C14546_worst']),g['fixed'],g['new'],g['worse']]))
    fields=dict(_TITLE_='二阶抗扰研究 · 第九组',_M1_=fmt(short['C34']),_M2_=fmt(short['C14546']),
        _M3_=str(trend['new']),_M4_=str(trend['fixed']),_T1_=''.join(methods),_T2_=''.join(stages),
        _A_=str(trend['improved']),_B_=str(trend['same']),_C_=str(trend['worse']),
        _Q_=f"{s['audit']['qp_checks']:,}",_K_=f"{s['audit']['max_kkt']:.2e}",
        _COUNT_=f"{s['audit']['prefix_pairs']:,}",_OLD1_=str(s['archive']['combined']['C34']['passed']),
        _OLD2_=str(s['archive']['combined']['C14546']['passed']),_STAGES_=json.dumps(STAGE_NAMES,ensure_ascii=False))
    groups=[]
    for j,name in enumerate(('controllers','coverage','grid','edges','dose','residual','noise','factor','detail-588','detail-644','recovery')):
        path='../../docs/design/preview-breadth-09-'+name
        groups.append(f'<figure id="chart{j}"><figcaption><b>{j+1:02d}　{TITLES[name]}</b> <span><a href="{path}.png">PNG</a>　<a href="{path}.svg">SVG</a></span></figcaption>'
                      f'<a href="{path}.png"><img loading="lazy" width="1920" height="{1392 if "detail" in name or name=="residual" else 992}" src="{path}.png" alt="{TITLES[name]}"></a></figure>')
    fields['_FIGS_']=''.join(groups)
    plots=[]
    indexed={(v['index'],v['method']):v for v in all_rows}
    for p in pairs:
        i=int(p['index'])
        a,b=[indexed[i,k] for k in PREVIEW]
        assert a['input_sha256']==b['input_sha256']==p['input_sha256']
        info={k:v for k,v in p.items() if k not in ('input_sha256',)}
        info.update(noise=a['seed'],series=[pack(a),pack(b)],results=[
             [k,indexed[i,k]['nrmse'],indexed[i,k]['action'],indexed[i,k]['paired_4s_rms_mm'],
              indexed[i,k]['trace'],indexed[i,k]['failed_gates']] for k in METHODS])
        plots.append(info)
    fields['_DATA_']=json.dumps(plots,separators=(',',':'),ensure_ascii=False,allow_nan=False)
    raw=TEMPLATE.read_text(encoding='utf-8')
    for key,value in fields.items():
        assert key in raw,key
        raw=raw.replace(key,value)
    (OUT/'report.html').write_text(raw,encoding='utf-8')


def build():
    s=load(OUT/'results-summary.json')
    cases=rows(OUT/'preview-pairs.csv')
    body(s,cases,metrics('presets')+[r for name in PHASES for r in metrics(name)])
    print('Report',len(cases),(OUT/'report.html').stat().st_size,flush=True)


if __name__=='__main__':
    build()
