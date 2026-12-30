"""Feedforward enters anti-windup, saved metadata and sampled reference channels consistently."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from controlstresslab.extended_controllers import ReferenceFeedforwardPID
from controlstresslab.experiment import default_config,validate_config
from controlstresslab.simulation import parameters


class FeedforwardChecks(unittest.TestCase):
    def test_pd_discards_integral_memory_including_saturated_branch(self):
        c=ReferenceFeedforwardPID(kp=2,ki=1,kd=0,anti_windup=True,reference_feedforward_gain=4.)
        c.command(1,0,.1);c.observe_applied(6.1)
        self.assertAlmostEqual(c._integral,.1)
        c.ki=0
        self.assertAlmostEqual(c.command(1,0,.1),6.)
        c.observe_applied(5.)
        self.assertEqual(c._integral,0.)
        self.assertEqual(c._pending_integral,0.)
    def test_complete_requested_action_drives_conditional_integration(self):
        c=ReferenceFeedforwardPID(kp=0,ki=1,kd=0,anti_windup=True,reference_feedforward_gain=4.)
        self.assertAlmostEqual(c.command(1,0,.1),4.1);c.observe_applied(3.)
        self.assertEqual(c._integral,0.)
        self.assertAlmostEqual(c.command(1,2,.1),3.9);c.observe_applied(3.)
        self.assertAlmostEqual(c._integral,-.1)
        self.assertEqual(parameters(c)["reference_feedforward_gain"],4.)
        c.reset();self.assertEqual(c._integral,0.)
    def test_old_configs_unchanged_and_optional_gain_is_explicit(self):
        original=default_config("second_order");self.assertEqual(validate_config(original),original)
        c=deepcopy(original);c["controllers"][1]["parameters"]["reference_feedforward_gain"]=4.
        self.assertEqual(validate_config(c),c)
        c["controllers"][1]["parameters"]["reference_feedforward_gain"]=-1.
        with self.assertRaises(ValueError):validate_config(c)
    def test_sampled_feedback_poles_unchanged_reference_channel_changes(self):
        try:from controlstresslab.frequency_model import compile_model,response
        except ImportError:self.skipTest("optional scientific dependencies unavailable")
        import numpy as np
        c=default_config("second_order");before=compile_model(c,"PID_aw")
        c["controllers"][1]["parameters"]["reference_feedforward_gain"]=4.;after=compile_model(c,"PID_aw")
        np.testing.assert_array_equal(before["closed"]["A"],after["closed"]["A"])
        a,b=response(before,[.5,1.]),response(after,[.5,1.])
        np.testing.assert_array_equal(a["L"],b["L"]);self.assertFalse(np.allclose(a["Y_R"],b["Y_R"]))

if __name__=="__main__":unittest.main()
