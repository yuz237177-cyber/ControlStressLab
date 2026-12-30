"""Check the extra target and its causal gate using only pre-C22 development data."""

import unittest
from unittest.mock import patch

import numpy as np

from preview_onset_reserve_mpc import PreviewOnsetReserveMPC
from preview_persistence_mpc import PreviewPersistenceMPC
from study_preview_onset_reserve import candidate, designs, pool_cases


class OnsetReserveChecks(unittest.TestCase):
    reference = [0.] * 25 + [.5] * 576

    def make(self, delay=.1):
        ctl = PreviewOnsetReserveMPC(self.reference, **candidate(22)['parameters'])
        ctl.configure_sampling(.02, delay)
        return ctl

    def simulate_gate(self, estimates):
        """Inject the estimates at the end of each command, as in the actual estimator."""
        ctl = self.make()
        self.assertEqual(ctl.reserve_decision_sample, 294)

        def step(controller, reference, measurement, dt):
            controller._observer_log.append(dict(estimated_disturbance=measurement,
                                                 internal_target=reference + .004))
            return 0.

        with patch.object(PreviewPersistenceMPC, 'command', step):
            for k, estimate in enumerate(estimates, start=284):
                ctl.k = k
                ctl.command(.5, estimate, .02)
                if k < 294:
                    self.assertFalse(ctl.reserve_active)
        return ctl

    def test_tenth_estimate_on_decision_sample_arrives_too_late(self):
        ctl = self.simulate_gate([0.] + [-.75]*12)
        decision = ctl._observer_log[10]
        self.assertFalse(decision['reserve_confirmed_before'])
        self.assertTrue(decision['reserve_active'])
        self.assertTrue(ctl._observer_log[11]['reserve_confirmed_before'])
        self.assertTrue(ctl.reserve_active)

    def test_either_sign_and_latched_decision(self):
        for sign in (-1, 1):
            ctl = self.simulate_gate([sign*.75]*10 + [0.]*125)
            self.assertFalse(ctl.reserve_active)
            self.assertTrue(ctl._observer_log[10]['reserve_confirmed_before'])
            self.assertTrue(all(row['reserve_extra_m']==0. for row in ctl._observer_log))
            ctl.reset()
            self.assertFalse(ctl.reserve_active)
            self.assertEqual(ctl._confirmation, 0)

    def test_broken_streak_and_logged_peak(self):
        ctl = self.simulate_gate([1.]*5 + [.74999] + [-1.]*4 + [0.]*125)
        peak = ctl._observer_log[406-284]
        self.assertTrue(ctl.reserve_active)
        self.assertAlmostEqual(peak['reserve_extra_m'], .014)
        self.assertAlmostEqual(peak['effective_target'], .518)
        self.assertEqual(peak['internal_target'], .504)
        ctl.reset()
        self.assertFalse(ctl.reserve_active)

    def test_profile_is_symmetric_and_quadratic_in_delay(self):
        points = np.arange(601)
        for lag in (0., .02, .06, .1):
            ctl = self.make(lag)
            base = ctl.reference_targets(points, .02)
            ctl.reserve_active = True
            delta = ctl.reference_targets(points, .02) - base
            self.assertTrue(np.all(delta[:375] == 0.) and np.all(delta[438:] == 0.))
            self.assertAlmostEqual(delta[406], .014*(lag/.1)**2)
            self.assertAlmostEqual(delta[390], .007*(lag/.1)**2)
            np.testing.assert_allclose(delta[374:439], delta[438:373:-1], atol=1e-15)
            if lag == 0.:
                np.testing.assert_array_equal(delta, np.zeros_like(delta))
            self.assertEqual(ctl.to_config()['reference_values'], self.reference)

    def test_invalid_parameters_and_noninteger_delay(self):
        for invalid in (-1e-6, .03001, float('nan')):
            with self.assertRaises(ValueError):
                PreviewOnsetReserveMPC(self.reference, **candidate(20)['parameters'], reserve_peak_m=invalid)
        with self.assertRaises(ValueError):
            self.make(.05)

    def test_existing_inputs_partitioned_without_overlap(self):
        cases, first, second = designs()
        self.assertEqual((len(cases), len(first), len(second)), (1132, 15, 105))
        self.assertEqual(len(set(first+second)), 120)
        history = pool_cases()
        self.assertEqual({i for i, (r, _) in enumerate(history) if not r['passed']}, set(first[:4]))
        for a, b in zip(first[:4], first[4:8]):
            short, long = [cases[i]['config'] for i in (a,b)]
            for name in ('plant','conditions','reference'):
                self.assertEqual(short[name], long[name])
            self.assertEqual({short['disturbance']['pulse_width_s'], long['disturbance']['pulse_width_s']},
                             {.6, 2.4})


if __name__ == '__main__':
    unittest.main()
