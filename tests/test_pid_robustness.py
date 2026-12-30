import unittest
import tempfile
from pathlib import Path
from copy import deepcopy
import numpy as np
from controlstresslab.frequency_model import compile_model
from controlstresslab.experiment import default_config
from controlstresslab.pid_robustness import sensitivity_peaks,sensitivity_values


class RobustnessTests(unittest.TestCase):
    def model(self):
        base=default_config();base["conditions"]["measurement_delay_s"]=.03
        return compile_model(base,"PID_aw")

    def test_state_channel_agreement_and_dc(self):
        model=self.model();theta=np.r_[0.,np.geomspace(.00001,3.141592653589793,70)]
        s,t=sensitivity_values(model,theta)
        closed=model["closed"];a=np.array(closed["A"]);b=np.array(closed["B"]);c=np.array(closed["C"]);d=np.array(closed["D"])
        for i,w in enumerate(theta):
            h=c@np.linalg.solve(np.exp(1j*w)*np.eye(len(a))-a,b)+d
            self.assertAlmostEqual(abs(t[i]+h[0,2]),0.,places=8)
            self.assertAlmostEqual(abs(s[i]+t[i]-1),0.,places=10)
        self.assertAlmostEqual(abs(s[0]),0.,places=8)

    def test_refinement_matches_dense_observation(self):
        model=self.model();result=sensitivity_peaks(model,129)
        observed=sensitivity_values(model,np.linspace(0,np.pi,10001))
        for name,values in zip(("S","T"),observed):
            peak=result["peaks"][name]["value"]
            self.assertGreaterEqual(peak+1e-9,max(abs(values)))
            self.assertLess(peak-max(abs(values)),.003)

    def test_reference_weights_do_not_change_feedback(self):
        model=self.model();other=deepcopy(model)
        other["parameters"].update(beta=.4,derivative_reference_weight=.9,reference_feedforward_gain=4.)
        a=sensitivity_values(model,[.01,.1,1.,np.pi]);b=sensitivity_values(other,[.01,.1,1.,np.pi])
        np.testing.assert_allclose(a,b)

    def test_unstable_and_invalid_domain_rejected(self):
        model=self.model();model["closed"]["A"]=[[1.01]]
        with self.assertRaises(ValueError):sensitivity_peaks(model)
        for values in ([-.1],[np.pi+.1],[float("nan")]):
            with self.assertRaises(ValueError):sensitivity_values(self.model(),values)

    def test_rejected_search_can_save_figures_without_selection(self):
        from controlstresslab.refinement_plots import build
        with tempfile.TemporaryDirectory() as temp:
            output=Path(temp)
            summary=dict(selected=None,candidates=[dict(candidate_id=0,parameters=dict(derivative_filter_s=.1),score=[0,1,1.,1.,.5,.8])])
            build(output,summary,[],False)
            self.assertEqual(len(list((output/"figures").glob("*.png"))),2)
            self.assertEqual(len(list((output/"figures").glob("*.svg"))),2)
            with self.assertRaises(FileExistsError):build(output,summary,[],False)


if __name__=="__main__":unittest.main()
