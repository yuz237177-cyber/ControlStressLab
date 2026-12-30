"""Bounded follow-up on observed difficult cases; no fresh data until all gates pass."""
import itertools,json,random,sys
from pathlib import Path
import study_preview_tenth_second as study
from controlstresslab.experiment import atomic_json,sha
OUT=study.OUT/'refinement'
PROTOCOL=study.ROOT/'docs/PREVIEW_TENTH_REFINEMENT_PROTOCOL.md'
PARAMETERS=[dict(ridge=r,move_weight=w,start_penalty=6.,end_penalty=2.,solver='bvls',solver_iterations=200)
    for r,w in itertools.product((.25,2.,16.),(1e-4,3e-4,1e-3))]
def score(records,cid,p):
    rows=[r for r in records if r['candidate_id']==cid]
    return dict(candidate_id=cid,parameters=p,passes=sum(r['passed'] for r in rows),cases=len(rows),
        worst_nrmse=max(r['nrmse'] if r['nrmse'] is not None else float('inf') for r in rows),
        worst_variation=max(r['input_variation_rate'] if r['input_variation_rate'] is not None else float('inf') for r in rows))
def main():
    if OUT.exists():raise FileExistsError(OUT)
    assert not (study.OUT/'frozen').exists()
    cases=study.read(study.OUT/'development/plan.json')['cases'];old=study.read(study.OUT/'development/results.json')
    chosen=[i for i,c in enumerate(cases) if c['family']=='no_load']
    for field in ('nrmse','input_variation_rate'):
        remaining=[i for i in range(80) if i not in chosen]
        remaining.sort(key=lambda i:(-max(r[field] for r in old if r['case_index']==i),i))
        chosen+=remaining[:8]
    assert len(chosen)==len(set(chosen))==24
    OUT.mkdir();(OUT/'protocol.md').write_bytes(PROTOCOL.read_bytes());(OUT/'runner-source.py').write_bytes(Path(__file__).read_bytes())
    source=study.read(study.OUT/'source-sha256.json');study.assert_sources(source)
    source.update({Path(__file__).relative_to(study.ROOT).as_posix():sha(Path(__file__)),PROTOCOL.relative_to(study.ROOT).as_posix():sha(PROTOCOL)})
    atomic_json(OUT/'source-sha256.json',source)
    screening=OUT/'screening';screening.mkdir();jobs=[]
    for cid,p in enumerate(PARAMETERS):
        for i in chosen:
            item=cases[i];jobs.append(dict(folder=str(screening/f'preview-c{cid}-{i:03d}'),config=item['config'],family=item['family'],
                method='preview',candidate_id=cid,parameters=p,case_index=i))
    random.Random(222031).shuffle(jobs)
    atomic_json(screening/'plan.json',dict(created=study.now(),case_indices=chosen,candidates=PARAMETERS,expected_runs=216,
        first_round_results_sha256=sha(study.OUT/'development/results.json'),source_sha256=source))
    records=study.execute(screening,jobs);scores=[score(records,i,p) for i,p in enumerate(PARAMETERS)]
    selected=sorted(scores,key=lambda c:(-c['passes'],c['worst_nrmse'],c['worst_variation'],c['candidate_id']))[:3]
    atomic_json(screening/'summary.json',dict(runs=216,candidates=scores,selected_for_full_development=selected))
    print('SCREEN',json.dumps(scores),flush=True)
    full=OUT/'full';full.mkdir()
    atomic_json(full/'plan.json',dict(created=study.now(),cases=cases,candidates=selected,expected_runs=240,source_sha256=source))
    jobs=study.jobs_for(full,cases,[('preview',s['candidate_id'],s['parameters']) for s in selected]);random.Random(222041).shuffle(jobs)
    records=study.execute(full,jobs);scores=[score(records,c['candidate_id'],c['parameters']) for c in selected]
    study.assert_sources(source)
    atomic_json(full/'summary.json',dict(runs=240,candidates=scores,all_source_hashes_match=True))
    eligible=[c for c in scores if c['passes']==c['cases']==80]
    selection=dict(eligible=bool(eligible),chosen=min(eligible,key=lambda c:(c['worst_nrmse'],c['worst_variation'],c['candidate_id'])) if eligible else None,
        created=study.now(),development_results_sha256=sha(full/'results.json'),source_sha256=source)
    atomic_json(OUT/'selection.json',selection);print('FULL',json.dumps(scores),flush=True)
if __name__=='__main__':main()
