"""Behavior checks for decay screening; slow Schur stability alone is insufficient."""
import math
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
try:
    from controlstresslab.stability import decay_summary, meets_decay
except ImportError:
    decay_summary = None


@unittest.skipIf(decay_summary is None, "optional numerical dependencies unavailable")
class DecayChecks(unittest.TestCase):
    def test_slow_stable_mode_fails_engineering_requirement(self):
        slow = decay_summary([[.9994]], .02)
        self.assertTrue(slow["numerically_stable"])
        self.assertFalse(meets_decay(slow, .1))
        self.assertAlmostEqual(slow["modal_efold_s"], -.02/math.log(.9994))
        self.assertTrue(meets_decay(decay_summary([[math.exp(-.2*.02)]], .02), .1))

    def test_hidden_unstable_or_boundary_mode_cannot_pass(self):
        for matrix in ([[.8, 0], [0, 1.01]], [[1.]], [[1.-1e-10]]):
            self.assertFalse(meets_decay(decay_summary(matrix, .02), .01))

    def test_nilpotent_and_invalid_inputs(self):
        s = decay_summary([[0., 3.], [0., 0.]], .02)
        self.assertTrue(s["finite_step_decay"])
        self.assertTrue(meets_decay(s, 100.))
        self.assertIsNone(s["decay_rate_per_s"])
        for matrix, dt in (([[float('nan')]], .02), ([[.5]], 0), ([[.5]], float('nan')), ([[1, 2]], .02)):
            with self.assertRaises(ValueError):
                decay_summary(matrix, dt)
        with self.assertRaises(ValueError):
            meets_decay(s, float('nan'))


if __name__ == "__main__": unittest.main()
