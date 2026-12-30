"""Independent boundaries for the guard and its evidence windows."""
import inspect
import unittest
import numpy as np
from preview_evidence_guard_mpc import PreviewEvidenceGuardMPC as Guard
from preview_width_window_mpc import PreviewWidthWindowMPC
from study_preview_evidence_guard import candidate,design,side,pool,scores
from advance_preview_evidence_guard import old_index


class GuardTests(unittest.TestCase):
    ref=[0.]*25+[.5]*576

    def controller(self,code=15146):
        c=Guard(self.ref,**candidate(code)['parameters'])
        c.configure_sampling(.02,.10)
        return c

    def test_corrob(self):
        for x,y,want in [(.020,0,.1),(-.020,0,.1),(.019,0,.97),(-.008,-.008,.1),
                         (.008,.008,.1),(-.008,.009,.97),(.009,.00799,.97)]:
            self.assertEqual(Guard.intervention(46,x,y,True),(want,0.))

    def test_cues(self):
        for a in (40,46):
            for j,amount in enumerate((0.,.020,.045)):
                for arm in (a+2*j,a+2*j+1):
                    self.assertEqual(Guard.intervention(arm,-.010,0,True)[1],amount)
                    for r in (-.00999,.015):
                        self.assertEqual(Guard.intervention(arm,r,0,True)[1],0.)
                    self.assertEqual(Guard.intervention(arm,-.015,0,False),(.1,0.))

    def test_plateau(self):
        c=self.controller()
        c.reserve_active=True
        coords=np.array([342,366,390,414,438])
        base=PreviewWidthWindowMPC._extra(c,coords)
        c.guard_height=.014
        np.testing.assert_allclose(c._extra(coords)-base,[0.,.007,.014,.007,0.],atol=1e-14)
        c.withdrawn=c.eligible=True
        np.testing.assert_allclose(c._extra(coords),0.)
        c.reset()
        self.assertEqual((c.guard_height,c.guard_boost,c.guard_arm),(0.,0.,40))

    def test_only_estimate_and_delay(self):
        self.assertEqual([side(m,.1) for m in (.8,.825,1.475,1.5)],['L',None,None,'H'])
        self.assertIsNone(side(1.8,.08))
        c=self.controller()
        self.assertEqual(list(inspect.signature(c.command).parameters),['reference','measurement','dt'])
        self.assertEqual(c.to_config()['reference_values'],self.ref)
        self.assertEqual((c.light_arm,c.heavy_arm),(51,46))

    def test_invalid(self):
        for arm in (True,39,52,50.1):
            with self.assertRaises(ValueError):
                Guard(self.ref,**(candidate(46)['parameters']|dict(heavy_arm=arm)))

    def test_cohorts(self):
        plan=design()
        self.assertEqual(len(old_index()),5268)
        self.assertEqual(len(pool()[0]),2040)
        self.assertEqual(len(set(sum(plan.values(),[]))),54)
        self.assertTrue(all(not pool()[1][i]['passed'][1] for i in (1984,1996,1990,1991)))

    def test_sort(self):
        def sample(cid,x):
            return dict(candidate_id=cid,passed=x<=.05,nrmse=x,input_variation_rate=1.)
        self.assertEqual([r['candidate_id'] for r in scores([sample(43,.03),sample(43,.05),sample(44,.05),
            sample(44,.02),sample(46,.06),sample(46,.01)])],[44,43,46])


if __name__=='__main__':
    unittest.main()
