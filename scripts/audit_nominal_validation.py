"""Use the independent exact input/freeze/metric summary audit for this study."""
from pathlib import Path
import audit_joint_validation as audit
if __name__=='__main__':
    audit.OUT=Path(__file__).resolve().parents[1]/'outputs/nominal-feedback-2026-11-03'
    audit.PHASE=audit.OUT/'nominal_feedback'
    audit.main()
