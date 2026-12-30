"""Build the paired archive, keeping the 120 s recovery gate distinct from the short task."""
from collections import Counter,defaultdict
from statistics import median, fmean
from pathlib import Path
import argparse

from analyze_breadth_effects import contributions, factor
from measure_preview_breadth import (ROOT,OUT,OLD,PHASES,PREVIEW,METHODS,sha,load,save,
                                    meta,measure,metrics,physical,rows,table)


def group_summary(g):
    item = dict(n=len(g), passed=sum(v['passed'] for v in g),
                worst_action=max(v['action'] for v in g), worst_clip=max(v['clip'] for v in g),
                worst_bound=max(v['bound'] for v in g),
                worst_residual=max((v['residual'] for v in g if v['residual'] is not None),default=None))
    tail = g[0]['family']=='long'
    for field in ('tail' if tail else 'nrmse','action','clip','solver'):
        item[field+'_failures'] = sum(field in v['failed_gates'].split('|') for v in g)
    key = 'tail_mm' if tail else 'nrmse'
    worst = max(g,key=lambda v:v[key])
    item.update(mean=fmean(v[key] for v in g),median=median(v[key] for v in g),
                worst=worst[key],worst_index=worst['index'],worst_trace=worst['trace'])
    if not tail:
        values = [v['paired_4s_rms_mm'] for v in g if v['no_load_index'] is not None]
        item.update(paired=len(values),paired_median_mm=median(values) if values else None,
                    paired_worst_mm=max(values,default=None),first_min_mm2s=min(v['first_700ms_mm2s'] for v in g),
                    first_over=sum(v['first_700ms_mm2s']>7187.5 for v in g))
    return item


def paired(short):
    temp = defaultdict(dict)
    for v in short:
        temp[v['input_sha256']][v['method']]=v
    assert len(temp)==670
    result = []
    for group in temp.values():
        assert set(group)==set(METHODS)
        a,b = (group[k] for k in PREVIEW)
        assert a['index']==b['index'] and a['estimate']==b['estimate']
        if b['delay'] != .1 or .8<b['estimate']<1.5:
            assert a['trace_sha256']==b['trace_sha256']
        entry = {k:a[k] for k in ('index','family','mass','estimate','delay','seed','amplitude','start','width','input_sha256')}
        entry.update(shift_pp=100*(b['nrmse']-a['nrmse']), identical_trace=a['trace_sha256']==b['trace_sha256'],
                     activated=b['arm']!=40,arm=b['arm'], boost=b['boost_steps'],prior=b['guard_prior_steps'],
                     status=('fixed' if b['passed'] else 'new') if a['passed']!=b['passed'] else ('pass' if b['passed'] else 'both'))
        for name,r in zip(PREVIEW,(a,b)):
            for k in ('nrmse','passed','action','clip','bound','residual','trace','pre_mm2s','load_mm2s','post_mm2s'):
                entry[name+'_'+k] = r[k]
        result.append(entry)
    result.sort(key=lambda r:r['index'])
    assert [v['index'] for v in result]==list(range(670))
    return result


def change(g):
    return dict(n=len(g), improved=sum(r['shift_pp']<0 for r in g), same=sum(r['shift_pp']==0 for r in g),
                worse=sum(r['shift_pp']>0 for r in g), identical=sum(r['identical_trace'] for r in g),
                fixed=sum(r['status']=='fixed' for r in g), new=sum(r['status']=='new' for r in g),
                both=sum(r['status']=='both' for r in g), mean_shift_pp=fmean(r['shift_pp'] for r in g),
                min_shift_pp=min(r['shift_pp'] for r in g), max_shift_pp=max(r['shift_pp'] for r in g),
                boost_cases=sum(r['boost']>0 for r in g), max_boost=max(r['boost'] for r in g),
                **{k+'_pass':sum(r[k+'_passed'] for r in g) for k in PREVIEW},
                **{k+'_worst':max(r[k+'_nrmse'] for r in g) for k in PREVIEW})


def aggregate(pairs):
    result=[]
    for name,fun in [('all',lambda r:'all'),('family',lambda r:r['family']),
        ('delay',lambda r:r['delay']),('mass',lambda r:r['mass']),('estimate',lambda r:r['estimate']),
        ('sign',lambda r:'positive' if r['amplitude']>0 else 'negative' if r['amplitude']<0 else 'zero'),
        ('amplitude',lambda r:r['amplitude']),('start',lambda r:r['start'] if r['amplitude'] else None),
        ('width',lambda r:r['width'] if r['amplitude'] else None),('arm',lambda r:r['arm']),
        ('dose-amplitude',lambda r:r['amplitude'] if r['family']=='dose' else None),
        ('noise-seed',lambda r:r['seed'] if r['family']=='noise' else None)]:
        subsets = defaultdict(list)
        for r in pairs:
            if fun(r) is not None:
                subsets[fun(r)].append(r)
        result.extend(dict(by=name,value=k,**change(v)) for k,v in sorted(subsets.items()))
    return result


def append_archive(pairs, long_data):
    old = rows(OLD/'development-metrics.csv')
    keys = list(old[0])
    union = []
    for i,r in enumerate(old+pairs):
        pathprefix = '../preview-repair-08/' if i<len(old) else ''
        v = {k:r[k] for k in keys if k in r}
        v.update(index=i, cohort='08' if i<len(old) else '09', local_index=r['index'])
        if i>=len(old):
            v['reused']=False
        for method in PREVIEW:
            key = method+'_trace'
            v[key] = (OUT/(pathprefix+v[key])).resolve().relative_to(ROOT).as_posix()
        union.append(v)
    distinct={r['input_sha256'] for r in union}
    assert len(distinct)==len(union)==2710
    table(OUT/'development-metrics.csv', union, keys+['cohort','local_index'])
    observed = load(OLD/'observed-after-validation.json')
    assert len(observed)==5268 and set(r['input_sha256'] for r in old)<=observed.keys()
    for r in pairs+[v for v in long_data if v['method']=='C34']:
        assert r['input_sha256'] not in observed
        observed[r['input_sha256']]='preview-breadth-09/'+r['family']
    assert len(observed)==5950
    save(OUT/'observed-after-development.json',observed)
    summary = dict(short=2710,observed=len(observed))
    for name,g in [('previous',old),('added',pairs),('combined',union)]:
        summary[name] = dict(n=len(g),physical=len(set(map(physical,g))),seeds=len({int(x['seed']) for x in g}),
            **{m:dict(passed=sum(str(r[m+'_passed'])=='True' for r in g),worst=max(float(r[m+'_nrmse']) for r in g))
               for m in PREVIEW})
    return summary


def integrity():
    reg = load(OUT/'registration.json')
    assert sha(OUT/'design.json')==reg['design_sha256'] and sha(OUT/'protocol.md')==reg['protocol_sha256']
    design = load(OUT/'design.json')
    sources = design['source_sha256']
    audits={}
    stages = design['order']+['presets','presets_long']
    for stage in stages:
        path = OUT/stage
        plan = load(path/'plan.json')
        assert plan['design_sha256']==reg['design_sha256'] and plan['environment']==design['environment']
        assert all(plan['source_sha256'].get(k)==v for k,v in sources.items())
        for k,v in plan['source_sha256'].items():
            assert sha(ROOT/k)==v,k
        data = load(path/'independent-raw-audit.json')
        assert data['passed'] and data['records']==plan['expected_runs'] and data['python']=='3.9.13'
        for k,v in data['audit_sha256'].items():
            assert sha(ROOT/'scripts'/k)==v,k
        raw=data.pop('files_sha256')
        for k,v in raw.items():
            assert sha(OUT/k)==v,k
        if stage in design['order']:
            gap=load(OUT/(stage+'-gap-check.json'))
            assert gap['audit_sha256']==sha(path/'independent-raw-audit.json')
            assert gap['source_sha256']==sha(ROOT/'scripts/check_preview_guard_gap.py')
            data.update(max_quadratic=gap['max_quadratic'])
        audits[stage]=dict(data,files=len(raw),audit_hash=sha(path/'independent-raw-audit.json'))
        print(stage,'verified',len(raw),flush=True)
    assert sum(r['records'] for r in audits.values())==design['expected_runs']==4260
    save(OUT/'audits.json',audits)
    return audits


def summarize(refresh=False):
    audits = integrity()
    get=measure if refresh else metrics
    short = get('presets') + [v for phase in PHASES for v in get(phase)]
    long_data = get('presets_long') + get('long')
    controls = get('factor')
    assert len(controls)==168 and len(short)==4020 and len(long_data)==72
    assert len({(v['input_sha256'],v['method']) for v in short+long_data+controls})==4260
    for data, name in [(short,'short'),(long_data,'recovery')]:
        data.sort(key=lambda r:(r['index'],r['method']))
        table(OUT/(name+'-runs.csv'),data)
    table(OUT/'all-failures.csv',[v for v in short+long_data+controls if not v['passed']])
    pairs=paired(short)
    table(OUT/'preview-pairs.csv',pairs)
    table(OUT/'preview-regressions.csv',[v for v in pairs if v['shift_pp']>0],list(pairs[0]))
    table(OUT/'preview-failures.csv',[v for v in pairs if v['status']!='pass'],list(pairs[0]))
    grouped=aggregate(pairs)
    table(OUT/'preview-groups.csv',grouped)
    archival=append_archive(pairs,long_data)
    for g in [short,long_data]:
        inputs={v['input_sha256'] for v in g}
        for m in METHODS:
            assert {v['input_sha256'] for v in g if v['method']==m}==inputs
    summary = dict(status='development_only', runs=4260, selection=False, validation=False, archive=archival,
        short={m:group_summary([v for v in short if v['method']==m]) for m in METHODS},
        recovery={m:group_summary([v for v in long_data if v['method']==m]) for m in METHODS},
        by_family={k:change([v for v in pairs if v['family']==k]) for k in PHASES},paired=change(pairs))
    assert all(v['paired']==404 for v in summary['short'].values())
    cells=factor()
    summary['factor']={k[:-6]:dict(passed=sum(r[k]<=.05 for r in cells),worst=max(r[k] for r in cells))
                       for k in cells[0] if k.endswith('_nrmse')}
    for k,value in summary['factor'].items():
        g = [v for v in controls+short if v['method']==k and v['input_sha256'] in {x['input_sha256'] for x in cells}]
        assert len(g)==24
        value['passed']=sum(v['passed'] for v in g)
    attribution=contributions(short)
    summary['max_reconstruction_error_mm']=max(v['max_error_mm'] for v in attribution)
    summary['audit']=dict(steps=sum(v.get('schedule_steps',0) for v in audits.values()),
        prefix_pairs=sum(v['causal_prefix_pairs'] for v in audits.values()),
        qp_checks=sum(v.get('sampled_epigraph_QPs',0) for v in audits.values()),
        max_kkt=max(v.get('max_sampled_epigraph_KKT',0) for v in audits.values()),
        max_physics_m=max(v['max_physical_error'] for v in audits.values()),
        max_metric=max(v['max_metric_error'] for v in audits.values()),
        high_linear=sum(v.get('gaps_above_1e_minus_7',0) for v in audits.values()),
        max_quadratic=max(v.get('max_quadratic',0) for v in audits.values()))
    save(OUT/'results-summary.json',summary)
    print(summary['paired'],archival,flush=True)


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--refresh',action='store_true',help='Re-extract all per-run features from raw CSV')
    summarize(ap.parse_args().refresh)
