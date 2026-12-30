"""Audit the final comparison and run the predeclared new validation if eligible."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from controlstresslab.experiment import atomic_json, sha
import study_preview_tenth_second as study


def audit(stage, python):
    environment = dict(os.environ, PYTHONPATH='', PYTHONUTF8='1', OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1')
    program = (
        "import json, sys; sys.path.insert(0, 'scripts'); "
        "import audit_preview_tenth_second as independent; "
        "print(json.dumps(independent.audit(independent.OUT / sys.argv[1])), flush=True)"
    )
    subprocess.run([python, '-c', program, stage], cwd=study.ROOT, env=environment, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--audit-python', required=True)
    parser.add_argument('--wait-minutes', type=int, default=90)
    args = parser.parse_args()

    phase = study.OUT / 'onset-guard'
    selection = phase / 'selection.json'
    end = time.monotonic() + args.wait_minutes * 60
    if not (phase / 'screening' / 'summary.json').exists():
        print('Waiting for the screening summary', flush=True)
    while not (phase / 'screening' / 'summary.json').exists():
        if time.monotonic() >= end:
            raise TimeoutError('Screening summary did not appear')
        time.sleep(15)
    audit('onset-guard/screening', args.audit_python)
    if not selection.exists():
        print('Waiting for complete development results', flush=True)
    while not selection.exists():
        if time.monotonic() >= end:
            raise TimeoutError('Development selection did not appear')
        time.sleep(15)
    if (phase / 'full' / 'summary.json').exists():
        audit('onset-guard/full', args.audit_python)

    subprocess.run([sys.executable, str(study.ROOT / 'scripts/freeze_preview_round3.py')], cwd=study.ROOT, check=True)

    validation = study.OUT / 'validation-r3'
    if not (validation / 'summary.json').exists():
        return
    audit('validation-r3', args.audit_python)
    audit('long-r3', args.audit_python)

    long = study.OUT / 'long-r3'
    fresh = study.read(validation / 'summary.json')
    recovery = study.read(long / 'summary.json')
    passed = fresh['preview_cases'] == fresh['preview_passes'] == 172 and recovery['recovery_passes'] == 12
    receipt = dict(finite_study_passed=passed, validation=fresh, long_recovery=recovery,
        validation_audit_sha256=sha(validation / 'independent-raw-audit.json'),
        recovery_audit_sha256=sha(long / 'independent-raw-audit.json'))
    target = study.OUT / 'frozen-r3' / 'validation-receipt.json'
    if target.exists():
        raise FileExistsError(target)
    atomic_json(target, receipt)
    print(json.dumps(receipt), flush=True)


if __name__ == '__main__':
    main()
