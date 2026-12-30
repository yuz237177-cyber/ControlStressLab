"""Check actual 2DOF/tracking behavior and the uncancelled sampled implementation."""
from copy import deepcopy
import math
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from controlstresslab.extended_controllers import ReferenceFeedforwardPID, TwoDOFFeedforwardPID
from controlstresslab.experiment import default_config, validate_config


class PaperPIDChecks(unittest.TestCase):
    def test_zero_extra_weights_preserve_old_clipped_control(self):
        p=dict(kp=1.3,ki=.5,kd=1.4,anti_windup=True,derivative_filter_s=.08,reference_feedforward_gain=4.)
        old,new=ReferenceFeedforwardPID(**p),TwoDOFFeedforwardPID(**p)
        for r,y in ((0,0),(.5,.1),(.5,.4),(.5,-2),(-.5,2),(0,.2)):
            a,b=old.command(r,y,.02),new.command(r,y,.02)
            self.assertEqual(a,b)
            applied=max(-5.,min(5.,a));old.observe_applied(applied);new.observe_applied(applied)
            self.assertEqual(old._integral,new._integral)

    def test_tracking_uses_complete_request_and_integrates_when_unsaturated(self):
        c=TwoDOFFeedforwardPID(kp=1.,ki=2.,kd=0.,anti_windup=True,reference_feedforward_gain=4.,anti_windup_tracking_s=.2)
        requested=c.command(1,0,.02)
        self.assertAlmostEqual(requested,5.04)
        c.observe_applied(3.)
        self.assertAlmostEqual(c._integral,.04+.1*(3.-5.04))
        following=c.command(1,.9,.02)
        expected=c._integral+.004
        c.observe_applied(following)
        self.assertAlmostEqual(c._integral,expected)
        c.reset();self.assertEqual(c._integral,0.)

    def test_reference_derivative_kick_is_finite_and_reset(self):
        c=TwoDOFFeedforwardPID(kp=1,ki=.5,kd=1.,anti_windup=True,derivative_filter_s=.1,
                               reference_feedforward_gain=4.,derivative_reference_weight=.25)
        c.command(0,0,.02);c.observe_applied(0.)
        requested=c.command(.5,0,.02)
        self.assertAlmostEqual(requested,2.505+.25*(1-math.exp(-.2))*.5/.02)
        self.assertGreater(requested,2.505)
        c.reset()
        self.assertAlmostEqual(c.command(.5,0,.02),2.505)

    def test_reject_invalid_tracking_grid_and_weights(self):
        for kwargs in (dict(beta=1.01),dict(derivative_reference_weight=-.1),dict(anti_windup_tracking_s=float('nan'))):
            with self.assertRaises(ValueError):TwoDOFFeedforwardPID(**kwargs)
        c=default_config("second_order")
        c["controllers"][1]["parameters"].update(reference_feedforward_gain=4.,derivative_reference_weight=.25,anti_windup_tracking_s=.2)
        self.assertEqual(validate_config(c),c)
        c["controllers"][1]["parameters"]["anti_windup_tracking_s"] = .001
        with self.assertRaises(ValueError):validate_config(c)

    def test_reference_weights_preserve_noise_channel_and_match_state_response(self):
        try:
            import numpy as np
            from controlstresslab.frequency_model import compile_model,response
        except ImportError:self.skipTest("numerical extras unavailable")
        c=default_config("second_order");c["conditions"]["measurement_delay_s"] = .06
        c["controllers"][1]["parameters"].update(reference_feedforward_gain=4.)
        before=compile_model(c,"PID_aw")
        c["controllers"][1]["parameters"].update(beta=.8,derivative_reference_weight=.35,anti_windup_tracking_s=.3)
        after=compile_model(c,"PID_aw")
        w=np.array([.4,1.,2.,7.]);rb,ra=response(before,w),response(after,w)
        np.testing.assert_allclose(rb["U_N"],ra["U_N"],rtol=1e-13)
        self.assertFalse(np.allclose(rb["Y_R"],ra["Y_R"]))
        a,b,cy,d=(np.array(after["closed"][k]) for k in ("A","B","C","D"))
        for i,omega in enumerate(w):
            transfer=cy@np.linalg.solve(np.exp(1j*omega*after["dt_s"])*np.eye(len(a))-a,b)+d
            self.assertAlmostEqual(abs(transfer[0,0]-ra["Y_R"][i]),0.,places=10)
            self.assertAlmostEqual(abs(transfer[1,2]-ra["U_N"][i]),0.,places=10)


if __name__=="__main__":unittest.main()
