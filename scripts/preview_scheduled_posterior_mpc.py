"""Identified-inertia action cost with bounded-likelihood pulse averaging."""
import numpy as np
from preview_tempered_pulse_mpc import PreviewTemperedPulseMPC
class PreviewScheduledPosteriorMPC(PreviewTemperedPulseMPC):
    def __init__(self,*args,quiet_base=.002,minimum_move_weight=.0002,mass_power=2.,internal_reference_offset=0.,**kwargs):
        if not 0<minimum_move_weight<=quiet_base or not 0<=internal_reference_offset<=.002 or mass_power!=2.:raise ValueError('invalid scheduled posterior settings')
        self.quiet_base=quiet_base;self.minimum_move_weight=minimum_move_weight;self.mass_power=mass_power;self.internal_reference_offset=internal_reference_offset
        kwargs['move_weight']=minimum_move_weight;super().__init__(*args,**kwargs)
    def feedback_state(self,current,measurement,dt):
        state=super().feedback_state(current,measurement,dt)
        self.move_weight=max(self.minimum_move_weight,self.quiet_base*(.5/float(self.masses[self.index]))**self.mass_power)
        return state
    def reference_targets(self,positions,dt):
        return np.array(self.reference_values)[positions]+np.where(positions*dt>=.5-1e-12,self.internal_reference_offset,0.)
    def command(self,reference,measurement,dt):
        u=super().command(reference,measurement,dt)
        self._observer_log[-1].update(effective_move_weight=self.move_weight,internal_target=reference+(self.internal_reference_offset if self.k*dt>=.5-1e-12 else 0.))
        return u
    def to_config(self):
        return dict(super().to_config(),action_cost='inertia_normalized_posterior',quiet_base=self.quiet_base,minimum_move_weight=self.minimum_move_weight,
            mass_power=self.mass_power,move_weight=self.minimum_move_weight,uses_estimated_mass_only=True,
            internal_reference_offset=self.internal_reference_offset,external_reference_unchanged=True,offset_counts_as_tracking_error=True)
