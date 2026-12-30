import json
from copy import deepcopy
from pathlib import Path
import unittest
import numpy as np
from controlstresslab.observer_compensation import PredictiveDOBPID,LeadLagPID,observer_matrices
from controlstresslab.extended_controllers import TwoDOFFeedforwardPID
from controlstresslab.compensation_model import linearize
from controlstresslab.experiment import scenario_for,plant_for_config
from controlstresslab.benchmark_design import controller_for
from controlstresslab.simulation import simulate

ROOT=Path(__file__).resolve().parents[1]

class ObserverTests(unittest.TestCase):
    def test_posterior_update_has_assigned_poles(self):
        a,b,l,_,_=observer_matrices(1.,.6,4.,5.,.02,3)
        actual=sorted(np.linalg.eigvals(a@ (np.eye(3)-np.outer(l,[1,0,0]))))
        np.testing.assert_allclose(actual,sorted(np.exp(-5*.02*np.array([.8,1,1.2]))),atol=1e-10)

    def test_disabled_compensation_exactly_preserves_pid(self):
        a=PredictiveDOBPID(dob_gain=0.,prediction_weight=0.);b=TwoDOFFeedforwardPID()
        a.reset();a.configure_sampling(.02,.06);b.reset()
        for i in range(30):
            r=.5 if i>5 else 0.;y=.1*np.sin(i)
            u=a.command(r,y,.02);v=b.command(r,y,.02);self.assertEqual(u,v)
            applied=min(.2,max(-.2,u));a.observe_applied(applied);b.observe_applied(applied)

    def test_input_history_tracks_applied_and_startup_is_causal(self):
        c=PredictiveDOBPID();c.reset();c.configure_sampling(.02,.06)
        for i in range(3):
            c.command(1.,0.,.02);c.observe_applied(.1*i)
            np.testing.assert_array_equal(c._observer,np.zeros(3))
        self.assertEqual(c._history,[0.,.1,.2])
        c.command(1.,.01,.02);c.observe_applied(.3)
        self.assertEqual(c._history,[.1,.2,.3])
        c.reset();self.assertFalse(c._initialized);self.assertEqual(c._history,[])

    def test_linear_model_matches_actual_delayed_reference_and_pulse(self):
        for extra in (dict(dob_bandwidth=5.,dob_gain=.5,prediction_weight=.5),dict(lead_time_s=.2,lag_time_s=.15)):
            base=json.loads((ROOT/'configs/experiment-second-order-pid-papers.json').read_text(encoding='utf-8'))
            base['controllers'][1]['parameters'].update(extra)
            base['conditions'].update(noise_std=0.,measurement_delay_s=.06,input_limit=1e6,duration_s=12.)
            base['reference'].update(amplitude=.01);base['disturbance'].update(amplitude=.01)
            model=linearize(base);a,b,c,d=[np.array(model['closed'][k]) for k in ('A','B','C','D')]
            s=scenario_for(base);run=simulate(plant_for_config(base),controller_for('PID_aw',base['controllers'][1]['parameters']),s)
            self.assertEqual(run.status,'completed');state=np.zeros(len(a))
            for row in run.rows[:-1]:
                u=np.array([row['reference_rad_s'],row['load_Nm'],0.]);value=c@state+d@u
                self.assertAlmostEqual(value[0],row['true_output_rad_s'],places=9)
                self.assertAlmostEqual(value[1],row['command_V'],places=8);state=a@state+b@u

    def test_unit_lead_lag_is_pid(self):
        a=LeadLagPID(lead_time_s=.2,lag_time_s=.2);b=TwoDOFFeedforwardPID()
        for i in range(30):
            self.assertEqual(a.command(.2,.01*i,.02),b.command(.2,.01*i,.02));a.observe_applied(.1);b.observe_applied(.1)

    def test_nominal_disturbance_estimate_uses_real_input_with_delay(self):
        from controlstresslab.extended_models import MassSpringDamper
        plant=MassSpringDamper();controller=PredictiveDOBPID(dob_bandwidth=4.,dob_gain=.5,prediction_weight=1.)
        controller.configure_sampling(.02,.1);outputs=[]
        for k in range(2000):
            outputs.append(plant.output);measurement=outputs[k-5] if k>=5 else 0.
            request=controller.command(0.,measurement,.02);applied=float(np.clip(request,-5,5))
            controller.observe_applied(applied);plant.advance(applied,.3,.02)
        self.assertAlmostEqual(controller._current_estimate[2],.3,places=6)

    def test_frequency_sine_uses_same_declared_sample_age(self):
        from controlstresslab.frequency_validation import sine_check
        from controlstresslab.frequency_model import compile_model,pole_summary
        from tempfile import TemporaryDirectory
        base=json.loads((ROOT/'configs/experiment-second-order-pid-papers.json').read_text(encoding='utf-8'))
        base['controllers'][1]['parameters'].update(dob_bandwidth=4.,dob_gain=.5,prediction_weight=1.)
        base['conditions']['measurement_delay_s']=.06
        model=compile_model(base,'PID_aw')
        with TemporaryDirectory() as folder:
            value=sine_check(base,model,pole_summary(model),Path(folder))
        self.assertEqual(value['state'],'passed')

if __name__=='__main__':unittest.main()
