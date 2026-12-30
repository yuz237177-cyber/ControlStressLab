"""Focused research checks, using the existing R4 counterexample evidence."""

import csv
from copy import deepcopy
import unittest
from unittest.mock import patch

from advance_preview_repair import long_pass
from preview_repair_mpc import PreviewRepairMPC
from preview_persistence_mpc import PreviewPersistenceMPC
from study_preview_repair import (BASE, FREEZE, MARGIN, INDICES, digest, input_payload, rank, read,
                                  screen_cases, study)
from study_preview_repair_02 import VARIANTS


def traces(p):
    with p.open(encoding='utf-8', newline='') as stream:
        return list(csv.DictReader(stream))


class RepairChecks(unittest.TestCase):
    def setUp(self):
        self.parameters = read(FREEZE)['chosen']['parameters']
        self.ref = [0.]*25 + [.5]*576
        self.cases = read(MARGIN/'plan.json')['cases']

    def test_neutral_settings_preserve_frozen_actions(self):
        controller = PreviewRepairMPC(self.ref, **self.parameters)
        controller.configure_sampling(.02, .1)
        trajectory = traces(MARGIN/'preview-c0-062/trace.csv')
        for k, row in enumerate(trajectory[:76]):
            command = controller.command(self.ref[k], float(row['measurement']), .02)
            self.assertAlmostEqual(command, float(row['requested_input']), places=10)
            controller.observe_applied(float(row['applied_input']))
        self.assertTrue(controller._observer_log[-1]['model_average_active'])

    def test_mass_threshold_and_cost_switch(self):
        controller = PreviewRepairMPC(self.ref, **self.parameters, light_duration_log_odds=4.,
                                      startup_move_weight=.00003)
        controller.configure_sampling(.02, .1)
        for index, slope, k, weight in [(12, 4., 59, .00003), (13, 8., 60, .0003)]:
            controller.index = index
            controller.k = k
            controller.open_outputs = [controller.open[:, 0].copy() for _ in range(k+1)]
            controller.measurements = [0.] * (k-controller.delay)
            controller.feedback_state(None, 0., .02)
            self.assertEqual(controller.posterior_log[-1]['duration_log_odds_used'], slope)
            self.assertEqual(controller.duration_log_odds, 8.)
            self.assertEqual(controller.move_weight, weight)

    def test_invalid_schedule(self):
        for invalid in ({'light_duration_log_odds': float('nan')}, {'startup_move_weight': 0}):
            with self.assertRaises(ValueError):
                PreviewRepairMPC(self.ref, **self.parameters, **invalid)

    def test_persistence_uses_only_previous_estimates_and_resets(self):
        ctl = PreviewPersistenceMPC(self.ref, **self.parameters, light_duration_log_odds=4.)
        selected = []
        forces = iter([1.] * 44 + [.99] + [-1.] * 45 + [0., 0.])

        def simulated_estimator(controller, *args):
            selected.append(controller.light_duration_log_odds)
            controller.posterior_log.append({})
            return [0., 0., next(forces)]

        with patch.object(PreviewRepairMPC, 'feedback_state', simulated_estimator):
            for _ in range(92):
                ctl.feedback_state(None, 0., .02)
        self.assertEqual(selected, [4.] * 90 + [8., 8.])
        self.assertEqual(ctl.posterior_log[45]['strong_run_before'], 0)
        self.assertEqual(ctl.posterior_log[90]['strong_run_before'], 45)
        self.assertEqual(ctl.light_duration_log_odds, 4.)
        ctl.reset()
        self.assertEqual(ctl.strong_run, 0)

    def test_invalid_persistence_rule(self):
        for invalid in ({'persistence_samples': 0}, {'persistence_force': -1.},
                        {'persistent_duration_log_odds': float('inf')}):
            with self.assertRaises(ValueError):
                PreviewPersistenceMPC(self.ref, **self.parameters, **invalid)

    def test_shortlist_uses_distinct_observed_inputs(self):
        baseline = [self.cases[i] for i in INDICES] + screen_cases()
        hashes = {digest(input_payload(r['config'])) for r in baseline}
        self.assertEqual(len(hashes), 26)
        observed = set(read(MARGIN/'plan.json')['input_sha256'])
        for folder in ('duration-prior/full', 'validation-r4'):
            observed.update(r['input_sha256'] for r in read(BASE/folder/'results.json') if r['method']=='preview')
        self.assertEqual(len(observed), 864)
        self.assertTrue(hashes <= observed)
        changed = deepcopy(baseline[0]['config'])
        changed['conditions']['seed'] = baseline[1]['config']['conditions']['seed']
        self.assertNotEqual(digest(input_payload(changed)), digest(input_payload(baseline[0]['config'])))

    def test_controller_signals_and_original_scoring(self):
        cfg = PreviewRepairMPC(self.ref, **(self.parameters | VARIANTS[12][1])).to_config()
        self.assertTrue(cfg['external_reference_unchanged'] and cfg['reference_only_preview'])
        self.assertFalse(cfg['true_mass_access'] or cfg['disturbance_preview'])
        self.assertEqual(cfg['reference_values'], self.ref)
        self.assertEqual(cfg['internal_reference_offset'], .004)
        self.assertEqual(cfg['input_limit'], 5.)

    def test_numerical_gate_has_priority(self):
        ok = dict(candidate_id=1, nrmse=.05, input_variation_rate=2., status='completed',
                  solver_unsuccessful_steps=0, maximum_projected_gradient=1e-7, metrics={'saturation_fraction': .1})
        self.assertTrue(study.performance_pass(ok))
        failed = dict(ok, candidate_id=2, nrmse=.01, solver_unsuccessful_steps=1)
        for r in (ok, failed):
            r['passed'] = study.performance_pass(r)
        self.assertEqual(rank([failed, ok])[0]['candidate_id'], 1)
        self.assertFalse(study.performance_pass(dict(ok, nrmse=.050000001)))
        self.assertFalse(long_pass(dict(failed, long_recovery_passed=True)))
        self.assertFalse(long_pass(dict(ok, long_recovery_passed=False)))
        self.assertTrue(long_pass(dict(ok, nrmse=.06, long_recovery_passed=True)))


if __name__ == '__main__':
    unittest.main(verbosity=2)
