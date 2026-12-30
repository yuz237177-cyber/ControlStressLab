"""First-move sparsity on the strongest fixed-cost likelihood-power baseline."""
import numpy as np
from preview_first_move_l1_mpc import PreviewFirstMoveL1MPC
from preview_tempered_pulse_mpc import PreviewTemperedPulseMPC
class PreviewFixedFirstMoveMPC(PreviewFirstMoveL1MPC):
    def __init__(self,*args,fixed_move_weight=.0003,internal_reference_offset=.002,**kwargs):
        if fixed_move_weight<=0 or not 0<=internal_reference_offset<=.004:raise ValueError('invalid fixed first-move configuration')
        self.fixed_move_weight=fixed_move_weight;self.internal_reference_offset=internal_reference_offset;super().__init__(*args,**kwargs)
    def feedback_state(self,current,measurement,dt):
        state=PreviewTemperedPulseMPC.feedback_state(self,current,measurement,dt)
        self.move_weight=self.fixed_move_weight;self.quiet_weight=self.fixed_move_weight;self.active_cost=self.fixed_move_weight
        self.excursion=0.;self.excursion_gate=0.;return state
    def reference_targets(self,positions,dt):
        return np.array(self.reference_values)[positions]+np.where(positions*dt>=.5-1e-12,self.internal_reference_offset,0.)
    def command(self,reference,measurement,dt):
        result=super().command(reference,measurement,dt);log=self._observer_log[-1]
        future=self.k+np.arange(1,self.horizon+1);key=(self.index,int(sum(future*dt<.5-1e-12)))
        solution=self.first_solvers[key][0].get_solution();log['preparation_QP_iterations']=log['solver_iterations'];log['solver_iterations']=int(solution.iterations)
        log['internal_target']=reference+(self.internal_reference_offset if self.k*dt>=.5-1e-12 else 0.)
        return result
    def to_config(self):
        p=dict(super().to_config())
        for name in ('quiet_floor','quiet_base','mass_power','active_ratio','active_floor','excursion_horizon_s','excursion_deadband_m','excursion_span_m','uses_estimated_mass_and_state_only'):p.pop(name,None)
        return dict(p,action_cost='fixed_L2_plus_first_move_L1',fixed_move_weight=self.fixed_move_weight,move_weight=self.fixed_move_weight,
            internal_reference_offset=self.internal_reference_offset,external_reference_unchanged=True,offset_counts_as_tracking_error=True,
            solver_iterations_column='actual Clarabel iterations')
