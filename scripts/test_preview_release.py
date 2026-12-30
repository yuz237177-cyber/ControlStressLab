"""Boundary and branch checks using synthetic estimates and the archived development inputs."""
import inspect
import unittest

import numpy as np

from preview_onset_reserve_mpc import PreviewOnsetReserveMPC
from preview_release_mpc import PreviewReleaseMPC
from study_preview_release import candidate, design, pool, branch
from advance_preview_release import old_index


class ReleaseChecks(unittest.TestCase):
    ref = [0.]*25+[.5]*576

    def controller(self,cid,delay=.1,mass_index=0):
        ctl = PreviewReleaseMPC(self.ref,**candidate(cid)['parameters'])
        ctl.configure_sampling(.02,delay)
        ctl.index = mass_index
        ctl.k = 300
        ctl.reserve_active = True
        return ctl

    def test_wide_profile_and_external_reference(self):
        ctl = self.controller(29)
        ctl._update_reserve(0.,.5)
        points = np.array([326,342,358,390,406,422,438])
        np.testing.assert_allclose(ctl.reference_targets(points,.02)-.504,[0.,.01,.02,.02,.02,.01,0.],atol=1e-14)
        self.assertEqual(ctl.to_config()['reference_values'],self.ref)
        self.assertEqual(list(inspect.signature(ctl.command).parameters),['reference','measurement','dt'])

    def test_branch_identity_even_after_negative_streak(self):
        for delay,index in ((0.,0),(.08,0),(.1,13),(.1,52)):
            ctl = self.controller(31,delay,index)
            for _ in range(12):
                ctl._update_reserve(-.8,.4)
            self.assertFalse(ctl.eligible or ctl.withdrawn or ctl.prompt)
            j = np.arange(294,500)
            np.testing.assert_array_equal(ctl._extra(j),PreviewOnsetReserveMPC._extra(ctl,j))

    def test_negative_streak_break_reset_and_latch(self):
        ctl = self.controller(29,mass_index=12)
        for f in [-1.]*9+[-.749]+[-.75]*9:
            ctl._update_reserve(f,0.)
            self.assertFalse(ctl.withdrawn)
        ctl._update_reserve(-.75,0.)
        self.assertTrue(ctl.withdrawn)
        ctl._update_reserve(0.,.8)
        self.assertTrue(ctl.withdrawn)
        self.assertEqual(ctl._extra(406),0.)
        ctl.reset()
        self.assertFalse(ctl.withdrawn or ctl.eligible or ctl.prompt or ctl.reserve_active)
        self.assertEqual(ctl.negative_run,0)

    def test_weak_evidence_recomputed_each_sample(self):
        ctl = self.controller(26)
        for k,force,quiet,expected in [(369,-.1,.25,True),(370,-.099,.5,False),
                                       (371,-.15,.249,False),(422,-.15,.5,True),(423,-.15,.5,False)]:
            ctl.k = k
            ctl._update_reserve(force,quiet)
            self.assertEqual(ctl.prompt,expected)
        ctl._confirmation = 9
        ctl.k = 380
        ctl._update_reserve(-.75,.5)
        self.assertFalse(ctl.prompt)

    def test_positive_force_does_not_cancel(self):
        ctl = self.controller(29)
        for _ in range(20):
            ctl._update_reserve(1.,.0)
        self.assertTrue(ctl.eligible)
        self.assertFalse(ctl.withdrawn or ctl.prompt)

    def test_decision_disabled(self):
        ctl = self.controller(31)
        ctl.reserve_active = False
        ctl._update_reserve(-.2,.5)
        self.assertFalse(ctl.eligible or ctl.prompt)
        self.assertAlmostEqual(ctl.reference_targets(np.array([406]),.02)[0],.504)

    def test_invalid_options(self):
        for key,value in [('plateau_m',.012),('early_response',1),('cancel_reserve',None)]:
            with self.assertRaises(ValueError):
                PreviewReleaseMPC(self.ref,**(candidate(29)['parameters']|{key:value}))

    def test_paired_design(self):
        cases,old,prior = pool()
        self.assertEqual(len(old_index()),4628)
        self.assertEqual(len(cases),1424)
        self.assertEqual([r['input_sha256'] for r in old],[r['input_sha256'] for _,r in prior])
        indices = design()
        self.assertEqual([len(v) for v in indices.values()],[12,31,264])
        self.assertFalse(set(indices['diagnosis'])&set(indices['screen']))
        self.assertTrue(set(indices['screen'])<=set(indices['regression']))
        self.assertEqual(sum(map(branch,old)),262)
        self.assertTrue(all(r['passed'] for i,r in enumerate(old) if i not in indices['regression']))


if __name__=='__main__':
    unittest.main()
