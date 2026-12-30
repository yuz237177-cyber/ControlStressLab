"""Small position reserve removed by observed event evidence or a declared deadline."""
import numpy as np
from preview_consistent_pulse_mpc import PreviewConsistentPulseMPC
class PreviewEventReserveMPC(PreviewConsistentPulseMPC):
    def __init__(self,*args,reference_reserve_offset=.008,**kwargs):
        if not 0<=reference_reserve_offset<=.012:raise ValueError('invalid event reserve')
        self.reference_reserve_offset=reference_reserve_offset;super().__init__(*args,**kwargs)
    def reset(self):
        super().reset();self.reserve_event_seen=False
    def to_config(self):
        return dict(super().to_config(),reference_reserve_mode='observed_event_then_deadline_fade',reference_reserve_offset=self.reference_reserve_offset,
            reserve_evidence_sigma2=100.,reserve_amplitude_threshold=.2,reserve_fade_start_s=10.4,reserve_fade_duration_s=.5,
            external_reference_unchanged=True,offset_counts_as_tracking_error=True)
    def feedback_state(self,current,measurement,dt):
        state=super().feedback_state(current,measurement,dt);fit=self.pulse_log[-1]
        if abs(fit['estimated_amplitude'])>=.2 and fit['fit_gain']>=100*self.noise_std**2:self.reserve_event_seen=True
        return state
    def reference_targets(self,positions,dt):
        time=positions*dt;factor=np.clip((10.9-time)/.5,0.,1.)*(time>=.5-1e-12)
        offset=0. if self.reserve_event_seen else self.reference_reserve_offset
        return np.array(self.reference_values)[positions]+offset*factor
    def command(self,reference,measurement,dt):
        u=super().command(reference,measurement,dt)
        target=float(self.reference_targets(np.array([self.k]),dt)[0])
        self._observer_log[-1].update(reserve_event_seen=self.reserve_event_seen,internal_target=target)
        return u
