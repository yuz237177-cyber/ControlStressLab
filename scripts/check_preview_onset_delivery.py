"""Check the local C20/C22 comparison and the archived single-run replay."""

import argparse
import csv
import json
from pathlib import Path

from advance_preview_onset_reserve import check_selection, long_pass
from check_preview_repair_delivery import verify
from run_preview_010 import checked_profile
from study_preview_onset_reserve import C20, OUT, ROOT, atomic_json, digest, input_payload, pool_cases, read, sha


def export_profile(frozen, case, receipt):
    """This is only a replay of the first predeclared diagnosis input."""
    target = (ROOT/'configs/research-preview-reserve.json' if receipt['finite_study_passed']
              else OUT/'frozen/research-replay-only.json')
    archive = OUT/'frozen'
    files = {}
    for name, filename in [('frozen_selection','selection.json'), ('validation_receipt','validation-receipt.json')]:
        path = archive/filename
        files[name+'_file'] = path.relative_to(ROOT).as_posix()
        files[name+'_sha256'] = sha(path)
    config = read((OUT/case['trace_file']).with_name('config.json'))
    assert digest(input_payload(config)) == case['input_sha256']
    profile = dict(schema='frozen-preview-candidate-1.0',
                   intended_use='Research replay of the worst C20 validation input. See the paired validation receipt.',
                   require_frozen_environment=True,
                   controller=dict(module=frozen['factory_module'], factory=frozen['factory_class'],
                                   parameters=frozen['chosen']['parameters']),
                   default_experiment=config, evidence=files)
    checked_profile(profile)
    if target.exists():
        assert read(target)==profile
    else:
        atomic_json(target,profile)
    return target


def check_replay(profile, case):
    folder = OUT/'frozen/integration-replay'
    integration = read(folder/'run.json')
    assert read(folder/'profile.json')==read(profile)
    assert integration['frozen_selection_sha256']==sha(OUT/'frozen/selection.json')
    assert integration['trace_sha256']==sha(folder/'trace.csv')==case['trace_sha256']
    assert integration['input_sha256']==case['input_sha256']
    assert integration['passed']==case['passed'] and integration['nrmse']==case['nrmse']
    for file in ('report.html','trajectory.png','trajectory.svg'):
        assert (folder/file).stat().st_size>0
    with (folder/'observer.csv').open(encoding='utf-8',newline='') as f:
        observed = list(csv.DictReader(f))
    assert len(observed)==600
    assert abs(float(observed[406]['reserve_extra_m'])-case['parameters']['reserve_peak_m'])<1e-12
    assert abs(float(observed[406]['effective_target'])-.504-case['parameters']['reserve_peak_m'])<1e-12
    return integration['trace_sha256']


def check_pairs(cid, receipt):
    baseline = {r['input_sha256']:r for r,_ in pool_cases()}
    data = read(OUT/'analysis.json')
    assert data['finite_study_passed']==receipt['finite_study_passed']
    html = (OUT/'replay.html').read_text(encoding='utf-8')
    replay = json.loads(html.split('const data=',1)[1].split(';\n',1)[0])
    shown = {r['new']['trace'] for r in replay}
    assert len(shown)==len(replay)
    assert all(len(r['new']['target'])==len(r['new']['extra'])==600 for r in replay)
    keys = set()
    passed = True
    for phase, n in [('regression',1132), ('fresh',292)]:
        rows = read(OUT/phase/'results.json')
        if phase=='fresh':
            baseline = {r['input_sha256']:r for r in rows if r['candidate_id']==20}
            assert not set(baseline) & keys
        new = {r['input_sha256']:r for r in rows if r['candidate_id']==cid}
        assert len(new)==len(baseline)==n and set(new)==set(baseline)
        keys.update(new)
        info = data['paired_stats'][phase]['全部']
        for name,group in [('baseline',baseline),('candidate',new)]:
            vals = [r['nrmse'] for r in group.values()]
            assert info[name]['passed']==sum(r['passed'] for r in group.values())
            assert abs(info[name]['mean_nrmse']-sum(vals)/n)<1e-12
            assert info[name]['worst_nrmse']==max(vals)
        for key,r in new.items():
            if not r['passed'] or not baseline[key]['passed']:
                assert r['trace_file'] in shown or any(
                    (OUT/i['old']['trace']).resolve()==(C20/baseline[key]['trace_file']).resolve()
                    for i in replay if phase=='regression')
            passed = passed and r['passed']
    long = read(OUT/'long/results.json')
    assert len(long)==12 and all(r['candidate_id']==cid and r['input_sha256'] not in keys for r in long)
    assert (passed and all(map(long_pass,long)))==receipt['finite_study_passed']
    return len(shown)


def main():
    if not __debug__:
        raise RuntimeError('Run with integrity checks enabled')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--export-profile', action='store_true')
    args=parser.parse_args()
    frozen=check_selection()
    cid=frozen['chosen']['candidate_id']
    receipt=read(OUT/'frozen/validation-receipt.json')
    assert receipt['frozen_selection_sha256']==sha(OUT/'frozen/selection.json')
    for phase,h in receipt['audit_sha256'].items():
        assert sha(OUT/phase/'independent-raw-audit.json')==h
    first=next(r for r in read(OUT/'diagnosis/results.json') if r['candidate_id']==cid and r['case_index']==0)
    if args.export_profile:
        print(export_profile(frozen,first,receipt))
        return
    profile=(ROOT/'configs/research-preview-reserve.json' if receipt['finite_study_passed']
             else OUT/'frozen/research-replay-only.json')
    checked_profile(read(profile))
    figures=verify(OUT)
    checks=dict(report=figures, pairs_in_replay=check_pairs(cid,receipt), profile_sha256=sha(profile),
                integration_trace_sha256=check_replay(profile,first), checks_passed=True,
                performance_passed=receipt['finite_study_passed'],
                validation_sha256=sha(OUT/'frozen/validation-receipt.json'))
    atomic_json(OUT/'delivery-checks.json',checks)
    print(figures['links'],'links,',figures['figure_pairs'],'figure pairs,',
          checks['pairs_in_replay'],'replay pairs, performance passed:',checks['performance_passed'])


if __name__=='__main__':
    main()
