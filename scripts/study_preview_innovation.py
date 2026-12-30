"""Predeclared continuous-innovation channel study on observed inputs only."""
import itertools,json,random,sys
from pathlib import Path
import study_preview_tenth_second as study
import study_preview_weighted as common
import frozen_preview_evaluation as evaluator
from controlstresslab.experiment import atomic_json,sha
OUT=study.OUT/'innovation';PROTOCOL=study.ROOT/'docs/PREVIEW_TENTH_INNOVATION_PROTOCOL.md'
MODULE='preview_innovation_pulse_mpc';CLASS='PreviewInnovationPulseMPC'
def develop():
    if OUT.exists():raise FileExistsError(OUT)
    assert not (study.OUT/'frozen-r2').exists();OUT.mkdir();old=study.read(study.OUT/'frozen/selection.json')
    version=old['source_sha256'];study.assert_sources(version)
    for p in (Path(__file__),PROTOCOL,study.ROOT/'scripts/preview_windowed_pulse_mpc.py',study.ROOT/'scripts/preview_consistent_pulse_mpc.py',study.ROOT/'scripts/preview_innovation_pulse_mpc.py'):
        version[p.relative_to(study.ROOT).as_posix()]=sha(p)
    atomic_json(OUT/'source-sha256.json',version);(OUT/'protocol.md').write_bytes(PROTOCOL.read_bytes())
    for name in version:
        dest=OUT/'source'/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes((study.ROOT/name).read_bytes())
    cases=study.read(study.OUT/'development/plan.json')['cases']+study.read(study.OUT/'validation/plan.json')['cases']
    prior=[r for r in study.read(study.OUT/'consistent/full/results.json') if r['candidate_id']==1]
    chosen=[i for i in range(80) if cases[i]['family']=='no_load']
    for key in ('nrmse','input_variation_rate'):
        ranked=sorted((r for r in prior if r['case_index'] not in chosen),key=lambda r:(-r[key],r['case_index']))
        chosen += [r['case_index'] for r in ranked[:12]]
    chosen += [i for i in range(252) if i not in chosen][:16];assert len(chosen)==len(set(chosen))==48
    specs=[dict(controller_type='innovation',parameters=dict(old['chosen']['parameters'],history_window_s=2.4,innovation_blend=b,force_sigma=q))
        for b,q in itertools.product((.01,.03,.1),(.1,.5))]
    screen=OUT/'screening';screen.mkdir();atomic_json(screen/'plan.json',dict(created=study.now(),case_indices=chosen,candidates=specs,expected_runs=288,source_sha256=version))
    jobs=common.jobs_for(screen,cases,list(enumerate(specs)),chosen);random.Random(232051).shuffle(jobs)
    rs=evaluator.execute(screen,jobs,MODULE,CLASS);scores=[common.score(rs,i,p) for i,p in enumerate(specs)]
    selected=sorted(scores,key=lambda s:(-s['passes'],s['worst_nrmse'],s['worst_variation'],s['candidate_id']))[:3]
    atomic_json(screen/'summary.json',dict(runs=288,candidates=scores,selected_for_full_development=selected));print('SCREEN',json.dumps(scores),flush=True)
    full=OUT/'full';full.mkdir();atomic_json(full/'plan.json',dict(created=study.now(),cases=cases,candidates=selected,expected_runs=756,source_sha256=version))
    jobs=common.jobs_for(full,cases,[(s['candidate_id'],s) for s in selected]);random.Random(232061).shuffle(jobs)
    rs=evaluator.execute(full,jobs,MODULE,CLASS);scores=[common.score(rs,s['candidate_id'],{k:s[k] for k in ('controller_type','parameters')}) for s in selected]
    study.assert_sources(version);atomic_json(full/'summary.json',dict(runs=756,candidates=scores,all_source_hashes_match=True))
    eligible=[s for s in scores if s['passes']==s['cases']==252]
    atomic_json(OUT/'selection.json',dict(eligible=bool(eligible),chosen=min(eligible,key=lambda s:(s['worst_nrmse'],s['worst_variation'],s['candidate_id'])) if eligible else None,
        created=study.now(),full_results_sha256=sha(full/'results.json'),source_sha256=version))
    print('FULL',json.dumps(scores),flush=True)
if __name__=='__main__':develop()
