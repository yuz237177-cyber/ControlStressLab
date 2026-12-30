"""Boundary tests cover time direction, exact cutoffs, priority and disabled branches."""
import inspect
import unittest
from unittest.mock import patch

from preview_width_window_mpc import PreviewWidthWindowMPC,PreviewReleaseMPC
from study_preview_width_window import candidate,design,finalists,selection,pool
from advance_preview_width_window import old_index


class WidthChecks(unittest.TestCase):
    ref = [0.]*25+[.5]*576

    def ctl(self,cid=34,delay=.10,mass_index=0):
        c = PreviewWidthWindowMPC(self.ref,**candidate(cid)['parameters'])
        c.configure_sampling(.02,delay)
        c.index = mass_index
        return c

    def feed(self,c,forces,start=123):
        for k,force in enumerate(forces,start):
            c.k = k
            c._record_estimate(force)

    def test_exact_window_and_latch(self):
        for cid in range(32,40):
            c = self.ctl(cid)
            self.feed(c,[-1.25]*9+[-1.249999]+[-1.25]*9)
            self.assertIsNone(c.width_anchor)
            self.feed(c,[-1.25],142)
            self.assertEqual(c.width_anchor,133)
            ages = []
            for age in range(10,80):
                c.k = 133+age
                if c._inside_window():
                    ages.append(age)
                c._record_estimate(0. if age<20 else -2.)
            self.assertEqual(ages,list(range(20 if cid<36 else 25,36)))
            self.assertEqual(c.width_anchor,133)
            c.reset()
            self.assertIsNone(c.width_anchor)
            self.assertEqual(c.width_count,0)

    def test_unchanged_branches(self):
        for delay,index,f in ((.08,0,-2.),(.10,13,-2.),(.10,0,2.),(.10,0,0.),(.10,12,-1.2499)):
            c = self.ctl(34,delay,index)
            self.feed(c,[f]*80)
            self.assertIsNone(c.width_anchor)
        c = self.ctl(34,.1,12)
        self.feed(c,[-1.25]*10)
        self.assertEqual(c.width_anchor,123)

    def test_persistence_wins_and_restore(self):
        c = self.ctl()
        self.feed(c,[-2.]*10)
        c.k = 145
        c.strong_run = 45
        self.assertFalse(c._inside_window())
        c.strong_run = 44
        self.assertTrue(c._inside_window())
        def fail(*args):
            self.assertEqual(c.light_duration_log_odds,-2.)
            raise RuntimeError('synthetic solver interruption')
        with patch.object(PreviewReleaseMPC,'feedback_state',side_effect=fail):
            with self.assertRaises(RuntimeError):
                c.feedback_state(0.,0.,.02)
        self.assertEqual(c.light_duration_log_odds,4.)

    def test_no_current_force_in_clock(self):
        c = self.ctl()
        self.feed(c,[-2.]*9)
        c.k = 132
        def fake(*args):
            c.posterior_log.append({})
            return (0.,0.,-2.)
        with patch.object(PreviewReleaseMPC,'feedback_state',side_effect=fake):
            c.feedback_state(0.,0.,.02)
        row = c.posterior_log[-1]
        self.assertEqual((row['width_anchor_before'],row['width_count_before'],row['width_window_active']),
                         (None,9,False))
        self.assertEqual(c.width_anchor,123)
        self.assertEqual(list(inspect.signature(c.command).parameters),['reference','measurement','dt'])
        self.assertEqual(c.to_config()['reference_values'],self.ref)

    def test_option_bounds(self):
        for k,v in [('lead_delays',0),('lead_delays',True),('window_log_odds',4.),('window_log_odds',-3.)]:
            with self.assertRaises(ValueError):
                PreviewWidthWindowMPC(self.ref,**(candidate(34)['parameters']|{k:v}))

    def test_frozen_development_set(self):
        cases,pairs = pool()
        self.assertEqual((len(cases),len(pairs),len(old_index())),(1716,1716,4932))
        plan = design()
        self.assertEqual([len(v) for v in plan.values()],[10,22,198])
        self.assertFalse(set(plan['diagnosis'])&set(plan['screen']))
        self.assertTrue(set(plan['diagnosis']+plan['screen'])<=set(plan['regression']))
        self.assertTrue(all(p['passed'][2] for i,p in enumerate(pairs) if i not in plan['regression']))

    def test_rank_order_and_failure_exclusion(self):
        def row(cid,x,v):
            return dict(candidate_id=cid,nrmse=x,input_variation_rate=v,passed=x<=.05)
        a = [row(i,.04,1.) for i in (36,35,34,33)]
        self.assertEqual(finalists(a),[33,34,35])
        b = [row(33,.03,1.),row(34,.02,1.5),row(35,.051,1.)]
        self.assertEqual(selection(a,b)['eligible'],[34,33])


if __name__=='__main__':
    unittest.main()
