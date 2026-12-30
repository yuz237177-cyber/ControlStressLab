"""Preserve the invalid batch; replay identical physical inputs with unique labels."""
from copy import deepcopy
from collections import Counter
import hashlib,json
from pathlib import Path
import run_compensation_study as study
ROOT=study.ROOT;OUT=ROOT/'outputs/filtered-predictor-2026-11-02';PHASE=OUT/'filtered_smith_dob'

def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,v):
    if p.exists():raise FileExistsError(p)
    p.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf-8')

def main():
    plan=read(OUT/'plan.json');cases=deepcopy(plan['training']);counts=Counter(c['case_id'] for c in cases)
    duplicates={k:v for k,v in counts.items() if v>1};assert len(duplicates)==32
    guard=OUT/'duplicate-guard-must-not-exist'
    try:study.stage(guard,plan['active'],[cases[0],cases[0]],plan['phases'][0]['candidates'][:1],'guard')
    except ValueError:assert not guard.exists()
    else:raise AssertionError('Duplicate guard failed')
    incident=dict(original_stage='filtered_smith_dob/development',original_selection_audit='selection-audit.json',
        original_selection_audit_valid_for_raw_evidence=False,original_runs=400,original_distinct_trace_files=368,
        duplicate_case_names=duplicates,reason='32 pairs of distinct physical inputs shared case_id; later raw files replaced earlier files',
        invalid_for_performance_acceptance=True,linear_screen_unaffected=True,guard_rejects_before_output=True,
        original_results_sha256=sha(PHASE/'development/results.json'),original_plan_sha256=sha(OUT/'plan.json'))
    write(OUT/'data-incident.json',incident)
    for c in cases:
        c['source_case_id']=c['case_id'];c['case_id']+='_'+c['input_sha256'][:12]
    assert len({c['case_id'] for c in cases})==400
    write(OUT/'recovery-plan.json',dict(cases=cases,candidates=plan['phases'][0]['candidates'][:1],
        original_plan_sha256=sha(OUT/'plan.json'),scope='Only labels changed; identical 400 physical inputs and current baseline; no new candidate selection'))
    study.PROTOCOL=ROOT/'docs/FILTERED_PREDICTOR_PROTOCOL.md'
    records=study.stage(PHASE/'development-recovered',plan['active'],cases,plan['phases'][0]['candidates'][:1],'development-recovery')
    old={r['stimulus_sha256']:r for r in read(PHASE/'development/results.json')}
    assert all(r['metrics']==old[r['stimulus_sha256']]['metrics'] for r in records)
    write(OUT/'recovery-receipt.json',dict(passed=True,replayed_runs=400,total_executed_runs=800,auditable_current_runs=400,
        metrics_identical_to_original_in_memory_records=True,physical_input_set_unchanged=True,
        source_sha256=sha(Path(__file__)),corrected_results_sha256=sha(PHASE/'development-recovered/results.json')))
    print('Recovered 400 unique-input baseline traces; 800 total executions including the retained invalid batch.')

if __name__=='__main__':main()
