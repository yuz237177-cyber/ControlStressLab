"""Build an offline, synchronized R4/repair trace inspector from audited evidence."""

import argparse
import csv
import json
import os
from pathlib import Path

from report_preview_repair import HISTORY, PREVIOUS, ROOT, digest, load_runs, read, sha, split_energy


def ordered_runs(root, phase):
    path = root/phase
    plan, rows, verified = load_runs(root, path)
    if not verified or len(rows) != plan['expected_runs']:
        raise ValueError(f'Need complete independently audited data in {path}')
    return sorted(rows, key=lambda r: r['case_index'])


def records(root, trace, row, cfg):
    if sha(trace) != row['trace_sha256'] or digest(read(trace.with_name('input.json'))) != row['input_sha256']:
        raise ValueError(f'Unexpected input or trace in {trace}')
    if cfg != read(trace.with_name('config.json')):
        raise ValueError('The paired configurations differ')
    with trace.open(encoding='utf-8', newline='') as stream:
        raw = list(csv.DictReader(stream))
    with trace.with_name('observer.csv').open(encoding='utf-8', newline='') as stream:
        obs = list(csv.DictReader(stream))
    if len(raw) != 601 or len(obs) != 600:
        raise ValueError('Replay requires a complete 12-second run')
    switch = next((int(r['sample_index']) for r in obs
                   if r.get('strong_run_before') == '45' and float(r['estimated_mass']) <= .8), None)
    reserve = {}
    if 'reserve_extra_m' in obs[0]:
        decision = row['controller']['reserve_decision_sample']
        reserve = dict(decision=decision, enabled=obs[decision]['reserve_active']=='True',
                       extra=[round(1000*float(r['reserve_extra_m']), 5) for r in obs],
                       target=[round(1000*(float(r['effective_target'])-float(raw[i]['reference'])), 5)
                               for i,r in enumerate(obs)])
    return dict(trace=Path(os.path.relpath(trace, root)).as_posix(), passed=row['passed'], switch=switch,
                nrmse=row['nrmse'], tv=row['input_variation_rate'],
                error=[round(1000*(float(r['output'])-float(r['reference'])), 5) for r in raw],
                applied=[round(float(r['applied_input']), 6) for r in raw[:-1]],
                estimate=[round(float(r['estimated_disturbance']), 6) for r in obs],
                **reserve, **split_energy(trace, row, cfg))


def reserve_pairs(root, cid):
    previous = ROOT/'outputs/preview-repair-04'
    history = {r['input_sha256']: (r, previous/r['trace_file']) for phase in ('regression', 'fresh')
               for r in ordered_runs(previous, phase) if r['candidate_id']==20}
    included = set()
    for phase in ('diagnosis', 'regression', 'fresh'):
        if not (root/phase/'independent-raw-audit.json').is_file():
            continue
        rows = ordered_runs(root, phase)
        if phase == 'fresh':
            history = {r['input_sha256']: (r, root/r['trace_file']) for r in rows if r['candidate_id']==20}
        selected = [r for r in rows if r['candidate_id']==cid]
        if phase != 'diagnosis' and {r['input_sha256'] for r in selected} != set(history):
            raise ValueError(f'Incomplete C20 pairing for {phase}')
        extremes = set()
        if phase != 'diagnosis':
            for key in (lambda r: r['nrmse'], lambda r: r['input_variation_rate'],
                        lambda r: r['nrmse'] - history[r['input_sha256']][0]['nrmse']):
                extremes.add(max(selected, key=key)['case_index'])
            if phase == 'fresh':
                for lo,hi in ((0,172),(172,268),(268,292)):
                    group = [r for r in selected if lo<=r['case_index']<hi]
                    extremes.add(max(group, key=lambda r:r['nrmse'])['case_index'])
            selected.sort(key=lambda r:-r['nrmse'])
        for row in selected:
            h, i = row['input_sha256'], row['case_index']
            if h in included:
                continue
            base, path = history[h]
            if phase == 'diagnosis':
                source = '原验收' if base['trace_file'].startswith('fresh/') else '原回归'
                label = f'诊断 · {source} #{base["case_index"]}'
            elif i in extremes or not row['passed'] or not base['passed']:
                group = '开发' if phase=='regression' else ('新验收' if i<172 else '新噪声' if i<268 else '近边界')
                label = f'{group} #{i}'
            else:
                continue
            included.add(h)
            yield label, base, path, row


def pairs(root):
    cid = read(root/'shortlist.json')['eligible'][0]
    if cid >= 21:
        yield from reserve_pairs(root, cid)
        return
    history = {r['input_sha256']: (r, HISTORY/r['trace_file']) for r in ordered_runs(HISTORY, '')}
    diagnosis = ordered_runs(root, 'diagnosis')
    for r in diagnosis:
        if r['candidate_id'] == cid:
            base, path = history[r['input_sha256']]
            yield f'补测 #{base["case_index"]}', base, path, r
    if cid == 20:
        previous = ROOT/'outputs/preview-repair-02'
        failures = {r['input_sha256']: r for r in ordered_runs(previous, 'regression') if not r['passed']}
        for r in ordered_runs(root, 'screen'):
            if r['input_sha256'] in failures:
                base = failures[r['input_sha256']]
                yield '持续负载 · C12 对照', base, previous/base['trace_file'], r
    for phase in ('regression', 'fresh'):
        if not (root/phase/'independent-raw-audit.json').exists():
            continue
        rows = ordered_runs(root, phase)
        if phase == 'regression':
            for old in ('duration-prior/full', 'validation-r4'):
                for r in ordered_runs(PREVIOUS, old):
                    if r['method'] == 'preview':
                        history[r['input_sha256']] = (r, PREVIOUS/r['trace_file'])
        else:
            history = {r['input_sha256']: (r, root/r['trace_file']) for r in rows if r['candidate_id'] == 0}
        selected = [r for r in rows if r['candidate_id'] == cid]
        if len(selected) != len(history) or {r['input_sha256'] for r in selected} != set(history):
            raise ValueError('Pairing incomplete')
        if phase == 'regression':
            selected = [r for r in selected if r['case_index'] not in read(root/'diagnosis/plan.json')['origin_indices']]
        # Always show violations on either side. Include the highest residual,
        # action and largest paired degradation even when all gates pass.
        worst = set()
        for key in (lambda r: r['nrmse'], lambda r: r['input_variation_rate'],
                    lambda r: r['nrmse'] - history[r['input_sha256']][0]['nrmse']):
            worst.add(max(selected, key=key)['case_index'])
        for r in sorted(selected, key=lambda x: -x['nrmse']):
            base, path = history[r['input_sha256']]
            if r['case_index'] in worst or not r['passed'] or not base['passed']:
                label = '开发' if phase == 'regression' else ('新验收' if r['case_index'] < 172 else '新噪声')
                yield f'{label} #{r["case_index"]}', base, path, r


def build(root):
    cases = []
    for label, base, path, row in pairs(root):
        cfg = read(path.with_name('config.json'))
        force, c = cfg['disturbance'], cfg['conditions']
        cases.append(dict(label=label, candidate=f'C{row["candidate_id"]}', seed=c['seed'],
                          baseline='R4' if base['candidate_id'] == 0 else f'C{base["candidate_id"]}',
                          mass=cfg['plant']['mass_kg'], delay=c['measurement_delay_s'],
                          start=force['start_s'], width=force['pulse_width_s'], force=force['amplitude'],
                          old=records(root, path, base, cfg), new=records(root, root/row['trace_file'], row, cfg)))
    html = (ROOT/'scripts/templates/preview_repair.html').read_text(encoding='utf-8')
    data = json.dumps(cases, allow_nan=False, separators=(',', ':'), ensure_ascii=False).replace('<', r'\u003c')
    (root/'replay.html').write_text(html.replace('/*EVIDENCE*/', data), encoding='utf-8')
    print(len(cases), 'pairs', root/'replay.html')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', nargs='?', type=Path, default=ROOT/'outputs/preview-repair-02')
    build(parser.parse_args().root.resolve())
