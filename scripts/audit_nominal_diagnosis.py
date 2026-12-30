"""Independent full-state nominal-mismatch diagnosis audit; no product imports."""
import json
from pathlib import Path
import numpy as np
import check_filtered_predictor_evidence as independent
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'outputs/nominal-model-diagnosis-2026-11-03'

def main():
    target=OUT/'independent-audit.json'
    if target.exists():raise FileExistsError(target)
    entries=independent.core.read(OUT/'models.json')['entries'];maximum=radius_error=0.
    assert len(entries)==144
    for e in entries:
        a=independent.core.independent_matrix(e['model'],e['plant']);difference=float(np.max(abs(a-np.array(e['model']['closed']['A']))));maximum=max(maximum,difference)
        error=abs(float(max(abs(np.linalg.eigvals(a))))-e['spectral_radius']);radius_error=max(radius_error,error)
        assert difference<1e-7 and error<1e-8
    result=dict(passed=True,matrices=144,max_matrix_difference=maximum,max_spectral_radius_difference=radius_error,closed_loop_runs=0)
    target.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))

if __name__=='__main__':main()
