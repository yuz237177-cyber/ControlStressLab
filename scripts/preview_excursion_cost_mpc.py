"""Continuous excursion-dependent move penalty; no actual-state access."""
import numpy as np
from preview_tempered_pulse_mpc import PreviewTemperedPulseMPC
class PreviewExcursionCostMPC(PreviewTemperedPulseMPC):
    def __init__(self,*args,quiet_floor=.0008,excursion_span=.01,**kwargs):
        if quiet_floor<=0 or excursion_span<=0:raise ValueError('invalid excursion schedule')
        self.quiet_floor=quiet_floor;self.excursion_span=excursion_span;super().__init__(*args,**kwargs)
    def feedback_state(self,current,measurement,dt):
        state=super().feedback_state(current,measurement,dt)
        self.quiet_weight=max(self.quiet_floor,.002*(.5/float(self.masses[self.index]))**2)
        self.active_cost=max(.00015,.2*self.quiet_weight)
        target=self.reference_values[min(self.k,len(self.reference_values)-1)]
        self.excursion=abs(target-state[0]-.2*state[1]);self.excursion_gate=float(np.clip((self.excursion-.003)/self.excursion_span,0.,1.))
        self.move_weight=(1-self.excursion_gate)*self.quiet_weight+self.excursion_gate*self.active_cost
        return state
    def command(self,reference,measurement,dt):
        u=super().command(reference,measurement,dt)
        self._observer_log[-1].update(effective_move_weight=self.move_weight,effective_quiet_weight=self.quiet_weight,
            effective_active_weight=self.active_cost,estimated_excursion=self.excursion,excursion_gate=self.excursion_gate)
        return u
    def to_config(self):
        return dict(super().to_config(),action_cost='estimated_excursion_continuous_schedule',quiet_floor=self.quiet_floor,
            quiet_base=.002,mass_power=2.,active_ratio=.2,active_floor=.00015,excursion_horizon_s=.2,
            excursion_deadband_m=.003,excursion_span_m=self.excursion_span,uses_estimated_mass_and_state_only=True)
