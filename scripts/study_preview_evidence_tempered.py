"""Test sustained evidence for suppressing pulse detections made from noise."""

import itertools

from research_development_phase import run


if __name__ == '__main__':
    specs = [dict(controller_type='evidence_tempered', parameters=dict(
        quiet_power=power, evidence_scale=scale, internal_reference_offset=.004,
        no_pulse_prior=.1, move_weight=.0003, history_window_s=2.4, solver='bvls', solver_iterations=200))
        for power, scale in itertools.product((1., 1.25), (.006, .012))]
    run('evidence-tempered', 'docs/PREVIEW_TENTH_EVIDENCE_TEMPERED_PROTOCOL.md',
        'preview_evidence_tempered_mpc', 'PreviewEvidenceTemperedMPC', specs,
        ['scripts/study_preview_evidence_tempered.py', 'scripts/preview_evidence_tempered_mpc.py',
         'scripts/preview_tempered_pulse_mpc.py', 'scripts/preview_posterior_pulse_mpc.py'], 254021)
