"""Verify complete rejected and baseline models without assuming Schur stability."""
import json
from pathlib import Path
import numpy as np
import check_filtered_predictor_evidence as independent
OUT=Path(__file__).resolve().parents[1]/'outputs/filtered-predictor-2026-11-02'

def main():
    target=OUT/'counterexample-audit.json'
    if target.exists():raise FileExistsError(target)
    entries=independent.core.read(OUT/'failure-models.json')['entries'];rows=[]
    for e in entries:
        a=independent.core.independent_matrix(e['model'],e['plant']);expected=np.array(e['model']['closed']['A'])
        difference=float(np.max(abs(a-expected)));assert difference<1e-7
        rho=float(max(abs(np.linalg.eigvals(a))))
        assert (rho<1) if e['candidate_id']==0 else (rho>1)
        rows.append(dict(candidate_id=e['candidate_id'],states=len(a),spectral_radius=rho,max_matrix_difference=difference))
    result=dict(passed=True,models=rows,scope='Complete fixed unsaturated local models; rejected mode is not a nonlinear global claim')
    target.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))

if __name__=='__main__':main()
