"""A declared small internal target offset; external reference and scoring stay unchanged."""
import numpy as np
from preview_consistent_pulse_mpc import PreviewConsistentPulseMPC
class PreviewReferenceReserveMPC(PreviewConsistentPulseMPC):
    def __init__(self,*args,internal_reference_offset=.002,**kwargs):
        if not 0<=internal_reference_offset<=.004:raise ValueError('invalid declared reference reserve')
        self.internal_reference_offset=internal_reference_offset;super().__init__(*args,**kwargs)
    def to_config(self):
        return dict(super().to_config(),internal_reference_offset=self.internal_reference_offset,external_reference_unchanged=True,
            offset_counts_as_tracking_error=True)
    def reference_targets(self,positions,dt):
        return np.array(self.reference_values)[positions]+np.where(positions*dt>=.5-1e-12,self.internal_reference_offset,0.)
    def command(self,reference,measurement,dt):
        u=super().command(reference,measurement,dt)
        self._observer_log[-1]['internal_target']=reference+(self.internal_reference_offset if self.k*dt>=.5-1e-12 else 0.)
        return u
