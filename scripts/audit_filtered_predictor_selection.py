"""Install the independent filtered predictor oracle for generic selection audit."""
from pathlib import Path
import check_filtered_predictor_evidence
import audit_pid_observer_joint as audit
if __name__=='__main__':
    audit.OUT=Path(__file__).resolve().parents[1]/'outputs/filtered-predictor-2026-11-02'
    audit.PHASE=audit.OUT/'filtered_smith_dob'
    if (audit.OUT/'recovery-receipt.json').exists():
        audit.DEVELOPMENT_FOLDER='development-recovered'
        audit.TARGET_NAME='selection-recovery-audit.json'
    audit.main()
