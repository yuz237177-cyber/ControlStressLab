"""Reduce action cost only for a supported, currently ongoing estimated load."""
import numpy as np
from preview_fast_pulse_mpc import PreviewFastPulseMPC
class PreviewGuardedPulseMPC(PreviewFastPulseMPC):
    def __init__(self,*args,quiet_weight=.0015,active_weight=.0003,evidence_threshold=24.,**kwargs):
        if not 0<active_weight<=quiet_weight or evidence_threshold<=0:raise ValueError('invalid cost gate')
        self.quiet_weight=quiet_weight;self.active_weight=active_weight;self.evidence_threshold=evidence_threshold
        kwargs['move_weight']=quiet_weight;super().__init__(*args,**kwargs)
    def reset(self):
        super().reset();self.move_weight=self.quiet_weight;self.confidence=0.
    def to_config(self):
        return dict(super().to_config(),move_weight=self.quiet_weight,action_cost='ongoing_evidence_gate',
            quiet_weight=self.quiet_weight,active_weight=self.active_weight,evidence_threshold=self.evidence_threshold,
            force_gate_low=.25,force_gate_span=.75)
    def feedback_state(self,current,measurement,dt):
        state=super().feedback_state(current,measurement,dt);gain=max(0.,self.pulse_log[-1]['fit_gain'])
        threshold=self.evidence_threshold*self.noise_std**2
        strength=max(0.,gain-threshold)/(gain+threshold)
        self.confidence=float(np.clip((abs(state[2])-.25)/.75,0.,1.))*strength
        self.move_weight=(1-self.confidence)*self.quiet_weight+self.confidence*self.active_weight
        return state
    def command(self,reference,measurement,dt):
        u=super().command(reference,measurement,dt)
        self._observer_log[-1].update(effective_move_weight=self.move_weight,action_cost_confidence=self.confidence)
        return u
