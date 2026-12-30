"""Independent reconstruction of all four fixed preset runs. No product imports."""
import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

for name in ('OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS'):
    os.environ[name] = '1'

import audit_preview_tenth_second as base
import check_compensation_evidence as equations
from audit_preview_tenth_second import read, sha, rows

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'outputs/preview-breadth-09'


def oracle(p, dt, delay):
    return equations.Oracle(p, dt, delay, adrc='relative_degree' in p)


def audit_shard(task):
    stage, groups = task
    base.OUT = OUT
    base.Oracle = oracle
    records = []
    pair_count = 0
    for group in groups:
        common = []
        for record, case in group:
            records.append(record)
            folder = (OUT/record['trace_file']).parent
            c = read(folder/'config.json')
            assert c == case['config'] and read(folder/'result.json') == record
            p = read(folder/'input.json')
            cond = c['conditions']
            assert p['plant'] == c['plant'] and p['duration_s'] == cond['duration_s']
            assert p['dt_s'] == cond['dt_s'] == .02 and p['measurement_delay_s'] == cond['measurement_delay_s']
            assert record['input_sha256'] == case['input_sha256']
            assert record['maximum_projected_gradient'] == record['solver_unsuccessful_steps'] == 0
            assert all(record['controller'][k] == v for k,v in record['parameters'].items())
            n = round(50*p['duration_s'])
            assert p['reference'] == [0.]*25 + [.5]*(n-24)
            d = c['disturbance']
            start, width = round(d['start_s']*50), round(d['pulse_width_s']*50)
            assert p['disturbance'] == [d['amplitude'] if start <= k < start+width else 0. for k in range(n+1)]
            raw = rows(folder/'trace.csv')
            assert len(raw) == n+1 and all(abs(float(v['time_s'])-k*.02) < 1e-10 and
                 abs(float(v['interval_s'])-(.02 if k<n else 0.)) < 1e-10 for k,v in enumerate(raw))
            common.append((p['disturbance'], [x['requested_input'] for x in raw[:-1]]))
        lag = round(cond['measurement_delay_s']*50)
        for (a,u),(b,v) in combinations(common, 2):
            first = next((k for k,(x,y) in enumerate(zip(a,b)) if x!=y), n)
            assert u[:first+lag+1] == v[:first+lag+1]
            pair_count += 1
    with TemporaryDirectory(dir=OUT/stage) as temp:
        part = Path(temp)
        (part/'plan.json').write_text(json.dumps(dict(expected_runs=len(records))), encoding='utf-8')
        (part/'results.json').write_text(json.dumps(records), encoding='utf-8')
        base.audit(part)
        data = read(part/'independent-raw-audit.json')
        for key in ('plan.json', 'results.json'):
            del data['files_sha256'][(part/key).relative_to(OUT).as_posix()]
    data['causal_prefix_pairs'] = pair_count
    return data


def audit(stage, workers):
    folder = OUT/stage
    target = folder/'independent-raw-audit.json'
    sources = {p.name:sha(p) for p in map(Path, (__file__, base.__file__, equations.__file__))}
    if target.exists():
        result = read(target)
        assert result['passed'] and sources == result['audit_sha256']
        for key, value in result['files_sha256'].items():
            assert sha(OUT/key) == value
        return result
    manifest = {stage+'/'+k:sha(folder/k) for k in ('plan.json','results.json')}
    plan, rr = read(folder/'plan.json'), read(folder/'results.json')
    design = read(OUT/'design.json')
    assert plan['design_sha256'] == sha(OUT/'design.json')
    phases = ['long'] if stage == 'presets_long' else ['grid','edges','dose','noise']
    cases = [c for k in phases for c in design['cases'][k]]
    assert cases == plan['cases'] and plan['input_sha256'] == [c['input_sha256'] for c in cases]
    presets = read(ROOT/'configs/experiment-second-order-nominal.json')['controllers']
    assert presets == plan['controllers'] and len(rr) == plan['expected_runs'] == len(cases)*4
    groups = defaultdict(list)
    seen = set()
    for r in rr:
        method, i, j = r['method'],r['case_index'],r['candidate_id']
        assert 1 <= j <= 4 and 0 <= i < len(cases) and (i,j) not in seen
        seen.add((i,j))
        assert dict(name=method,parameters=r['parameters']) == presets[j-1]
        assert folder in (OUT/r['trace_file']).resolve().parents
        c = cases[i]['config']
        groups[method,c['plant']['mass_kg'],c['conditions']['measurement_delay_s'],c['conditions']['seed']].append((r,cases[i]))
    chunks = [[] for _ in range(workers)]
    for group in sorted(groups.values(), key=len, reverse=True):
        min(chunks,key=lambda x:sum(map(len,x))).append(group)
    result = dict(passed=True, records=0, causal_prefix_pairs=0, python=sys.version.split()[0],
        audit_sha256=sources, scope='All noise, delay, physical outputs, preset command recursions, paired prefixes, original metric gates and recovery checks')
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for part in pool.map(audit_shard, [(stage,c) for c in chunks if c]):
            assert part['passed'] and not manifest.keys() & part['files_sha256'].keys()
            manifest.update(part['files_sha256'])
            for key in ('records','causal_prefix_pairs'):
                result[key] += part[key]
            for key in ('max_physical_error','max_metric_error','max_baseline_recursion_error'):
                result[key] = max(result.get(key,0.),part[key])
    assert result['records'] == len(rr)
    for key in ('plan.json','results.json'):
        assert manifest[stage+'/'+key] == sha(folder/key)
    with target.open('x',encoding='utf-8') as f:
        json.dump(dict(result,files_sha256=manifest), f, indent=2, allow_nan=False)
    return result


if __name__ == '__main__':
    if not __debug__ or sys.version_info[:3] != (3,9,13):
        raise RuntimeError('Independent 3.9.13 interpreter with assertions required')
    ap = argparse.ArgumentParser()
    ap.add_argument('--workers', type=int, default=4)
    args = ap.parse_args()
    for stage in ('presets','presets_long'):
        data = audit(stage,args.workers)
        print(stage, {k:v for k,v in data.items() if k!='files_sha256'}, flush=True)
