"""Pair by the complete simulated input. Keep the original gates separate from diagnostics."""
import argparse
import csv
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
from statistics import fmean, median
from itertools import groupby

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'outputs/preview-breadth-09'
OLD = ROOT/'outputs/preview-repair-08'
PHASES = ('grid', 'edges', 'dose', 'noise')
PRESETS = ('PI', 'PID_aw', 'TwoDOF_PID', 'LADRC')
PREVIEW = ('C34', 'C14546')
METHODS = PRESETS + PREVIEW


def read(path):
    return path.read_text(encoding='utf-8-sig')


def load(path):
    return json.loads(read(path))


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+'\n', encoding='utf-8')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def table(path, rows, headers=None):
    with path.open('w', newline='', encoding='utf-8-sig') as f:
        writer = csv.DictWriter(f, fieldnames=headers or list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def rows(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def physical(row):
    return (float(row['mass']), float(row['delay']), float(row['amplitude']),
            float(row['start']) if float(row['amplitude']) else 0.,
            float(row['width']) if float(row['amplitude']) else 0.)


def meta(case):
    c = case['config']
    cond, d = c['conditions'], c['disturbance']
    return dict(index=case['global_index'], family=case['family'], mass=c['plant']['mass_kg'],
                delay=cond['measurement_delay_s'], seed=cond['seed'], amplitude=d['amplitude'],
                start=d['start_s'], width=d['pulse_width_s'], input_sha256=case['input_sha256'])


def key_without_force(c):
    return tuple(c[k] for k in ('family','mass','delay','seed','start','width'))


def detailed_trace(r):
    path = OUT/r['trace_file']
    assert sha(path) == r['trace_sha256']
    return rows(path)


def features(c, r, baseline=None):
    raw = detailed_trace(r)
    long = c['family']=='long'
    n = 6000 if long else 600
    assert len(raw) == n+1 and r['status'] == 'completed'
    m = r['method'] if r['method'] != 'preview' else 'C'+str(r['candidate_id'])
    start = round(50*c['start'])
    end = start + round(50*c['width'])
    lag = round(50*c['delay'])
    e = [1000*(float(v['output'])-float(v['reference'])) for v in raw]
    def cost(a,b):
        return math.fsum(v*v for v in e[a:b])/50
    before, during, after = cost(25,start), cost(start,end), cost(end,n)
    assert abs(math.sqrt((before+during+after)/((n-25)/50))/500-r['nrmse']) < 1e-10
    # No-load rows use nominal split times only. A missing match stays blank.
    dist = peak = incremental_action = matched = None
    if baseline is not None:
        reference, b_index = baseline
        until = start+lag+1
        assert all(x['requested_input']==y['requested_input'] for x,y in zip(raw[:until],reference[:until]))
        assert all(x['output']==y['output'] for x,y in zip(raw[:start+1],reference[:start+1]))
        diff = [1000*(float(v['output'])-float(w['output'])) for v,w in zip(raw[start:start+200],reference[start:start+200])]
        assert len(diff)==200
        dist, peak = math.sqrt(fmean(x*x for x in diff)), max(map(abs,diff))
        incremental_action = fmean(abs(float(v['applied_input'])-float(w['applied_input']))
                            for v,w in zip(raw[start:start+200],reference[start:start+200]))
        matched = b_index
    clipped = r['metrics']['saturation_fraction']
    err_ok = r['tail_max_error'] <= .01 if long else r['nrmse'] <= .05
    reasons = []
    if not err_ok:
        reasons.append('tail' if long else 'nrmse')
    if r['input_variation_rate'] > 2:
        reasons.append('action')
    if clipped > .1:
        reasons.append('clip')
    if r['solver_unsuccessful_steps'] or r['maximum_projected_gradient'] > 1e-7:
        reasons.append('solver')
    assert (r['long_recovery_passed'] == err_ok if long else r['passed'] == (not reasons))
    guard = dict(arm=None,boost_steps=0,boost_before=0,boost_load=0,boost_after=0,
                 longest_boost=0,guard_prior_steps=0,first_est_N_s=None,first_limit_s=None)
    if r['method']=='preview':
        with (OUT/r['trace_file']).with_name('observer.csv').open(encoding='utf-8-sig', newline='') as f:
            log = list(csv.DictReader(f))
        assert len(log) == n
        boost = [float(v.get('guard_boost',0.)) > 0 for v in log]
        guard.update(arm=max(int(v.get('guard_arm',40)) for v in log),
                     boost_steps=sum(boost),boost_before=sum(boost[:start]),
                     boost_load=sum(boost[start:end]),boost_after=sum(boost[end:]),
                     longest_boost=max((len(list(g)) for k,g in groupby(boost) if k),default=0),
                     guard_prior_steps=sum(float(v.get('guard_prior',.1))>.9 for v in log))
        if c['amplitude']:
            guard['first_est_N_s'] = next((i/50 for i in range(start,end)
                if float(log[i]['estimated_disturbance'])*math.copysign(1,c['amplitude'])>=1.),None)
            guard['first_limit_s'] = next((i/50 for i in range(start,end)
                if abs(float(raw[i]['applied_input']))>=5.-1e-8),None)
    return dict(c, method=m, estimate=r['estimated_mass'], passed=not reasons, failed_gates='|'.join(reasons),
                nrmse=r['nrmse'] if not long else None, tail_mm=1000*r['tail_max_error'] if long else None,
                action=r['input_variation_rate'], clip=clipped, bound=r['bound_occupancy'],
                residual=r['maximum_projected_gradient'] if r['method']=='preview' else None,
                pre_mm2s=before, load_mm2s=during, post_mm2s=after, first_700ms_mm2s=cost(25,60),
                load_peak_mm=max(map(abs,e[start:end])), post_peak_mm=max(map(abs,e[end:n])),
                no_load_index=matched, paired_4s_rms_mm=dist, paired_4s_peak_mm=peak, paired_4s_mae_N=incremental_action,
                **guard, trace=r['trace_file'],trace_sha256=r['trace_sha256'])


def measure(stage):
    folder = OUT/stage
    plan = load(folder/'plan.json')
    assert plan['design_sha256']==sha(OUT/'design.json')
    data = load(folder/'results.json')
    assert len(data)==plan['expected_runs']
    targets = [meta(v) for v in plan['cases']]
    by_method = defaultdict(dict)
    for r in data:
        index = r['case_index']
        assert r['input_sha256'] == targets[index]['input_sha256']
        group = by_method[r['candidate_id']]
        assert index not in group
        group[index] = r
    result = []
    for group in by_method.values():
        assert len(group)==len(targets)
        controls = {key_without_force(c):(detailed_trace(group[i]), c['index'])
                    for i,c in enumerate(targets) if not c['amplitude']}
        for i,c in enumerate(targets):
            base = controls[key_without_force(c)] if c['amplitude'] and c['family']!='dose' else None
            result.append(features(c,group[i],base))
    result.sort(key=lambda v:(v['index'],v['method']))
    table(OUT/(stage+'-metrics.csv'), result)
    for name in sorted({r['method'] for r in result}):
        ss = [r for r in result if r['method']==name]
        subset = [r['paired_4s_rms_mm'] for r in ss if r['paired_4s_rms_mm'] is not None]
        print(stage,name,len(ss),sum(r['passed'] for r in ss), len(subset),
              round(median(subset),4) if subset else None,flush=True)
    return result


def metrics(stage):
    path = OUT/(stage+'-metrics.csv')
    if not path.exists():
        return measure(stage)
    data = rows(path)
    for row in data:
        for name,value in row.items():
            if name in ('family','method','failed_gates','trace','trace_sha256','input_sha256'):
                continue
            if name == 'passed':
                assert value in ('True','False')
                row[name] = value=='True'
            else:
                row[name] = (None if not value else int(value) if value.isdigit() else float(value))
    return data


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('stages', nargs='+', choices=(*PHASES,'presets','presets_long','factor','long'))
    for stage in parser.parse_args().stages:
        measure(stage)
