"""Causality and full-state consistency of the optional filtered predictor."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
from controlstresslab.benchmark_design import controller_for
from controlstresslab.compensation_model import linearize
from controlstresslab.experiment import scenario_for,plant_for_config,validate_config
from controlstresslab.simulation import simulate

ROOT=Path(__file__).resolve().parents[1]
def config(weight=1.):
    c=json.loads((ROOT/'configs/experiment-second-order-joint.json').read_text(encoding='utf-8'))
    c['controllers'][1]['parameters'].update(smith_filter_s=.1,smith_prediction_weight=weight)
    c['conditions']['measurement_delay_s']=.1
    return c
def run(c):return simulate(plant_for_config(c),controller_for('PID_aw',c['controllers'][1]['parameters']),scenario_for(c))

class FilteredPredictorTests(unittest.TestCase):
    def test_disabled_branch_exactly_matches_baseline_and_resets(self):
        c=config(0.);a=run(c);old=deepcopy(c)
        for k in ('smith_filter_s','smith_prediction_weight'):old['controllers'][1]['parameters'].pop(k)
        b=run(old);self.assertEqual(a.status,'completed');self.assertEqual(a.rows,b.rows)
        controller=controller_for('PID_aw',c['controllers'][1]['parameters']);controller.configure_sampling(.02,.1);controller.command(.5,0.,.02);controller.observe_applied(.2);controller.reset()
        self.assertFalse(controller._smith_initialized);self.assertEqual(controller._smith_history,[])

    def test_complete_linear_state_matches_actual_noise_and_disturbance(self):
        c=config(.5);c['conditions'].update(input_limit=1e6,duration_s=6.,noise_std=.0001);c['reference']['amplitude']=.005;c['disturbance'].update(amplitude=.005,start_s=2.)
        model=linearize(c);self.assertIn('smith_filtered_residual',model['state_labels'])
        a,b,co,di=[np.array(model['closed'][k]) for k in ('A','B','C','D')];r=run(c);s=scenario_for(c);noise=s.noise_sequence();state=np.zeros(len(a))
        # Noise at sample zero would initialize the actual predictor from its
        # first measurement; use delayed sampling and zero startup measurement.
        for i,row in enumerate(r.rows[:-1]):
            inputs=np.array([row['reference_rad_s'],row['load_Nm'],noise[i]]);expected=co@state+di@inputs
            self.assertAlmostEqual(expected[0],row['true_output_rad_s'],places=9);self.assertAlmostEqual(expected[1],row['command_V'],places=8);state=a@state+b@inputs

    def test_unannounced_pulse_does_not_change_early_control(self):
        c=config(1.);c['conditions']['measurement_delay_s']=.3;c['disturbance'].update(start_s=2.,amplitude=.8)
        a=run(c);c['disturbance']['amplitude']=0.;b=run(c)
        for x,y in zip(a.rows,b.rows):
            if x['time_s']<2.32-1e-12:self.assertEqual(x['command_V'],y['command_V'])

    def test_unity_dc_residual_uses_measured_level_with_model_mismatch(self):
        c=controller_for('PID_aw',config()['controllers'][1]['parameters']);c.configure_sampling(.02,.1)
        for _ in range(3500):c.command(.7,.7,.02);c.observe_applied(2.)
        self.assertAlmostEqual(c._observer_log[-1]['pid_measurement'],.7,places=8)

    def test_public_frequency_checks_and_configuration_guards(self):
        from controlstresslab.frequency_model import compile_model,pole_summary
        from controlstresslab.frequency_validation import consistency,sine_check
        c=config(1.);model=compile_model(c,'PID_aw')
        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory);self.assertEqual(consistency(c,model,folder)[0]['state'],'passed')
            self.assertEqual(sine_check(c,model,pole_summary(model),folder)['state'],'passed')
        c['controllers'][1]['parameters'].pop('dob_bandwidth')
        with self.assertRaises(ValueError):validate_config(c)

if __name__=='__main__':unittest.main()
