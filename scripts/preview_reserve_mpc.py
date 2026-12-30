"""Internal reserve-reference policy; external scored reference stays unchanged."""
import numpy as np
from preview_pulse_mpc import PreviewPulseMPC

class PreviewReserveMPC(PreviewPulseMPC):
    def __init__(self,*args,reserve_library,reserve_gain=1.,stop_evidence=6.,**kwargs):
        self.reserve_library={float(k):tuple(v) for k,v in reserve_library.items()};self.reserve_gain=reserve_gain;self.stop_evidence=stop_evidence
        super().__init__(*args,**kwargs)
        if any(len(v)!=len(self.reference_values) for v in self.reserve_library.values()):raise ValueError('reserve library and reference lengths differ')
    def reset(self):super().reset();self.reserve_stopped=False
    def to_config(self):
        return dict(super().to_config(),reserve_library={str(k):list(v) for k,v in self.reserve_library.items()},reserve_gain=self.reserve_gain,stop_evidence=self.stop_evidence,
            external_scored_reference_unchanged=True)
    def feedback_state(self,current,measurement,dt):
        state=super().feedback_state(current,measurement,dt)
        if self.pulse_log[-1]['fit_gain']>self.stop_evidence*self.noise_std**2:self.reserve_stopped=True
        return state
    def reference_targets(self,positions,dt):
        original=super().reference_targets(positions,dt)
        if self.reserve_stopped:return original
        mass=float(self.masses[self.index]);weight=np.clip((mass-.5)/1.3,0.,1.)
        target=(1-weight)*np.array(self.reserve_library[.5])[positions]+weight*np.array(self.reserve_library[1.8])[positions]
        return original+self.reserve_gain*(target-original)
