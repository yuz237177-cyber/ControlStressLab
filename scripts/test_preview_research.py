"""Meaningful research interface, causality and prediction checks."""
from copy import deepcopy
import json,sys,unittest
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from preview_bank_mpc import forecast_matrices,bank_matrices
from preview_pulse_mpc import PreviewPulseMPC
from controlstresslab.experiment import scenario_for,plant_for_config
from controlstresslab.simulation import simulate

class PreviewResearchChecks(unittest.TestCase):
    def test_condensed_forecast_matches_state_recursion(self):
        dt=.02;n=30;i=13;f,g=forecast_matrices(i,dt,n);_,a,b,_,_=bank_matrices(dt,0,.5,.005)
        state=np.array([.2,-.1,.8]);rng=np.random.default_rng(37);u=rng.uniform(-5,5,n);actual=[];x=state.copy()
        for v in u:x=a[i]@x+b[i]*v;actual.append(x[0])
        np.testing.assert_allclose(f@state+g@u,actual,rtol=1e-11,atol=1e-12)
    def paired_runs(self,field,a,b,duration):
        duration=4.
        c=json.loads((ROOT/'configs/experiment-second-order-nominal.json').read_text(encoding='utf-8'));c['conditions'].update(measurement_delay_s=.2,duration_s=duration,seed=212041);c['disturbance'].update(start_s=1.2,pulse_width_s=.6,amplitude=2.)
        outputs=[]
        for value in (a,b):
            case=deepcopy(c);case['disturbance'][field]=value;s=scenario_for(case)
            ctl=PreviewPulseMPC([s.reference.at(k*s.dt_s) for k in range(round(duration/.02)+1)],solver='bvls',solver_iterations=200,ridge=.25)
            r=simulate(plant_for_config(case),ctl,s);self.assertEqual(r.status,'completed',r.reason)
            self.assertTrue(all(abs(row['applied_V'])<=5 for row in r.rows if row['applied_V'] is not None));outputs.append((r,ctl))
        return outputs
    def test_unknown_sign_cannot_change_control_before_sensor_arrival(self):
        (a,_),(b,_)=self.paired_runs('amplitude',-2.,2.,1.6)
        for x,y in zip(a.rows,b.rows):
            if x['time_s']<1.42-1e-12:self.assertEqual(x['command_V'],y['command_V'])
    def test_unknown_future_end_not_passed_as_preview(self):
        (a,ctl),(b,_)=self.paired_runs('pulse_width_s',.6,2.4,2.2)
        for x,y in zip(a.rows,b.rows):
            if x['time_s']<2.02-1e-12:self.assertEqual(x['command_V'],y['command_V'])
        metadata=ctl.to_config();self.assertFalse(metadata['disturbance_preview']);self.assertFalse(metadata['true_mass_access']);self.assertFalse(metadata['true_pulse_information'])
        self.assertTrue(all(row['projected_gradient']<1e-7 for row in ctl._observer_log))
if __name__=='__main__':unittest.main(verbosity=2)
