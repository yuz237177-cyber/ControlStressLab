"""One fixed cost schedule driven by the already estimated nominal mass."""
import numpy as np
from preview_guarded_pulse_mpc import PreviewGuardedPulseMPC
class PreviewMassScheduledMPC(PreviewGuardedPulseMPC):
    def __init__(self,*args,quiet_low=.001,quiet_high=.002,**kwargs):
        if not 0<quiet_low<=quiet_high:raise ValueError('invalid nominal-mass cost schedule')
        self.quiet_low=quiet_low;self.quiet_high=quiet_high
        kwargs['quiet_weight']=(quiet_low+quiet_high)/2
        super().__init__(*args,**kwargs)
    def reset(self):
        self.quiet_weight=(self.quiet_low+self.quiet_high)/2;super().reset()
    def to_config(self):
        return dict(super().to_config(),action_cost='mass_scheduled_ongoing_evidence_gate',
            quiet_weight=(self.quiet_low+self.quiet_high)/2,move_weight=(self.quiet_low+self.quiet_high)/2,
            quiet_low=self.quiet_low,quiet_high=self.quiet_high,mass_schedule_uses_estimate_only=True)
    def feedback_state(self,current,measurement,dt):
        factor=float(np.clip((float(self.masses[self.index])-.5)/1.3,0.,1.))
        self.quiet_weight=self.quiet_low+(self.quiet_high-self.quiet_low)*factor
        return super().feedback_state(current,measurement,dt)
    def command(self,reference,measurement,dt):
        u=super().command(reference,measurement,dt)
        self._observer_log[-1]['effective_quiet_weight']=self.quiet_weight
        return u
