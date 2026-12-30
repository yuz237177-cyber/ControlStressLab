"""Continuous-observer control as a fully paired, bounded alternative to pulse hypotheses."""
import itertools,json,random,sys
from pathlib import Path
import study_preview_tenth_second as study
import study_preview_weighted as common
import frozen_preview_evaluation as evaluator
from controlstresslab.experiment import atomic_json,sha
from controlstresslab.tuning_protocol import input_payload,digest
OUT=study.OUT/'kalman';PROTOCOL=study.ROOT/'docs/PREVIEW_TENTH_KALMAN_PROTOCOL.md';MODULE='preview_bank_mpc';CLASS='PreviewBankMPC'
def develop():
    if OUT.exists():raise FileExistsError(OUT)
    OUT.mkdir();cases=study.read(study.OUT/'development/plan.json')['cases']+study.read(study.OUT/'validation/plan.json')['cases']+study.read(study.OUT/'validation-r2/plan.json')['cases']
    assert len(cases)==len({digest(input_payload(c['config'])) for c in cases})==424
    version=study.read(study.OUT/'source-sha256.json');study.assert_sources(version)
    for p in (Path(__file__),PROTOCOL,Path(common.__file__),Path(evaluator.__file__)):version[p.relative_to(study.ROOT).as_posix()]=sha(p)
    atomic_json(OUT/'source-sha256.json',version);(OUT/'protocol.md').write_bytes(PROTOCOL.read_bytes())
    for name in version:
        dest=OUT/'source'/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes((study.ROOT/name).read_bytes())
    anchor={r['case_index']:r for r in study.read(study.OUT/'reserve-cost/full/results.json') if r['candidate_id']==2}
    anchor.update({r['case_index']+80:r for r in study.read(study.OUT/'validation/results.json') if r['method']=='preview'})
    anchor.update({r['case_index']+252:r for r in study.read(study.OUT/'validation-r2/results.json') if r['method']=='preview'})
    no=[i for i in range(424) if cases[i]['family']=='no_load'];chosen=sorted(no,key=lambda i:(-anchor[i]['input_variation_rate'],i))[:16]
    for key,count in (('nrmse',12),('input_variation_rate',16)):
        rest=sorted((i for i in range(424) if i not in chosen),key=lambda i:(-anchor[i][key],i));chosen+=rest[:count]
    chosen += [i for i in range(424) if i not in chosen][:4];assert len(chosen)==len(set(chosen))==48
    specs=[dict(controller_type='kalman',parameters=dict(force_sigma=q,move_weight=w,solver='bvls',solver_iterations=200))
        for q,w in itertools.product((.05,.1,.3),(.001,.003,.01))]
    screen=OUT/'screening';screen.mkdir();atomic_json(screen/'plan.json',dict(created=study.now(),case_indices=chosen,candidates=specs,expected_runs=432,source_sha256=version))
    jobs=common.jobs_for(screen,cases,list(enumerate(specs)),chosen);random.Random(242021).shuffle(jobs)
    rs=evaluator.execute(screen,jobs,MODULE,CLASS);scores=[common.score(rs,i,p) for i,p in enumerate(specs)]
    selected=sorted(scores,key=lambda s:(-s['passes'],s['worst_nrmse'],s['worst_variation'],s['candidate_id']))[:3]
    atomic_json(screen/'summary.json',dict(runs=432,candidates=scores,selected_for_full_development=selected));print('SCREEN',json.dumps(scores),flush=True)
    full=OUT/'full';full.mkdir();atomic_json(full/'plan.json',dict(created=study.now(),cases=cases,candidates=selected,expected_runs=1272,source_sha256=version))
    jobs=common.jobs_for(full,cases,[(s['candidate_id'],s) for s in selected]);random.Random(242031).shuffle(jobs)
    rs=evaluator.execute(full,jobs,MODULE,CLASS);scores=[common.score(rs,s['candidate_id'],{k:s[k] for k in ('controller_type','parameters')}) for s in selected]
    study.assert_sources(version);atomic_json(full/'summary.json',dict(runs=1272,candidates=scores,all_source_hashes_match=True))
    eligible=[s for s in scores if s['passes']==s['cases']==424]
    atomic_json(OUT/'selection.json',dict(eligible=bool(eligible),chosen=min(eligible,key=lambda s:(s['worst_nrmse'],s['worst_variation'],s['candidate_id'])) if eligible else None,
        created=study.now(),full_results_sha256=sha(full/'results.json'),source_sha256=version))
    print('FULL',json.dumps(scores),flush=True)
if __name__=='__main__':develop()
