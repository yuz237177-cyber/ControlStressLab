"""Scale effort penalties by the identified inertia, without true mass access."""
import numpy as np
from preview_reference_reserve_mpc import PreviewReferenceReserveMPC
class PreviewInertiaCostMPC(PreviewReferenceReserveMPC):
    def __init__(self,*args,quiet_base=.002,mass_power=1.,negative_ratio=.3,positive_ratio=.75,**kwargs):
        if not 0<quiet_base or not 0<=mass_power<=2 or not 0<negative_ratio<=positive_ratio<=1:raise ValueError('invalid inertia schedule')
        self.quiet_base=quiet_base;self.mass_power=mass_power;self.negative_ratio=negative_ratio;self.positive_ratio=positive_ratio
        super().__init__(*args,**kwargs)
    def feedback_state(self,current,measurement,dt):
        state=super().feedback_state(current,measurement,dt)
        self.quiet_weight=self.quiet_base*(.5/float(self.masses[self.index]))**self.mass_power
        sign=float(np.clip((state[2]+.25)/.5,0.,1.))
        ratio=self.negative_ratio+(self.positive_ratio-self.negative_ratio)*sign
        self.effective_active_weight=self.quiet_weight*ratio
        self.move_weight=(1-self.confidence)*self.quiet_weight+self.confidence*self.effective_active_weight
        return state
    def to_config(self):
        p=dict(super().to_config())
        for name in ('quiet_low','quiet_high','quiet_weight','active_weight','positive_active_weight'):p.pop(name,None)
        return dict(p,action_cost='inertia_normalized_reserve_schedule',quiet_base=self.quiet_base,mass_power=self.mass_power,
            negative_ratio=self.negative_ratio,positive_ratio=self.positive_ratio,move_weight=self.quiet_base,
            uses_estimated_mass_only=True)
