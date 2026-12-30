"""Estimate-dependent action costs reflect the task's asymmetric actuator reserve."""
import numpy as np
from preview_mass_scheduled_mpc import PreviewMassScheduledMPC
class PreviewAsymmetricCostMPC(PreviewMassScheduledMPC):
    def __init__(self,*args,positive_active_weight=.0006,**kwargs):
        self.positive_active_weight=positive_active_weight
        super().__init__(*args,**kwargs)
        if not self.active_weight<=positive_active_weight<=self.quiet_low:raise ValueError('invalid asymmetric action cost')
    def to_config(self):
        return dict(super().to_config(),action_cost='reserve_aware_mass_schedule',positive_active_weight=self.positive_active_weight,
            active_cost_uses_estimated_force_only=True)
    def feedback_state(self,current,measurement,dt):
        state=super().feedback_state(current,measurement,dt)
        sign=float(np.clip((state[2]+.25)/.5,0.,1.))
        self.effective_active_weight=self.active_weight+(self.positive_active_weight-self.active_weight)*sign
        self.move_weight=(1-self.confidence)*self.quiet_weight+self.confidence*self.effective_active_weight
        return state
    def command(self,reference,measurement,dt):
        u=super().command(reference,measurement,dt)
        self._observer_log[-1]['effective_active_weight']=self.effective_active_weight
        return u
