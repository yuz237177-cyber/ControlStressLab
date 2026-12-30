"""Retain continuous measured position/velocity feedback alongside bounded pulse fitting."""
from preview_consistent_pulse_mpc import PreviewConsistentPulseMPC
class PreviewInnovationPulseMPC(PreviewConsistentPulseMPC):
    def __init__(self,*args,innovation_blend=.03,**kwargs):
        if not 0<=innovation_blend<=1:raise ValueError('invalid state innovation blend')
        self.innovation_blend=innovation_blend;super().__init__(*args,**kwargs)
    def to_config(self):
        return dict(super().to_config(),state_fusion='MHE_force_with_continuous_KF_position_velocity',innovation_blend=self.innovation_blend)
    def feedback_state(self,current,measurement,dt):
        state=super().feedback_state(current,measurement,dt)
        self.unmixed_state=state.copy();self.kalman_state=current.copy()
        state[:2]=(1-self.innovation_blend)*state[:2]+self.innovation_blend*current[:2]
        return state
    def command(self,reference,measurement,dt):
        u=super().command(reference,measurement,dt)
        self._observer_log[-1].update(unmixed_output=float(self.unmixed_state[0]),unmixed_velocity=float(self.unmixed_state[1]),
            kalman_output=float(self.kalman_state[0]),kalman_velocity=float(self.kalman_state[1]))
        return u
