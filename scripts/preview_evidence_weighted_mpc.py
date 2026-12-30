"""Smooth action-cost adaptation using only the historical pulse-fit evidence."""
from preview_fast_pulse_mpc import PreviewFastPulseMPC

class PreviewEvidenceWeightedMPC(PreviewFastPulseMPC):
    def __init__(self,*args,quiet_weight=.002,active_weight=1e-5,evidence_scale=12.,**kwargs):
        if quiet_weight<=0 or not 0<active_weight<=quiet_weight or evidence_scale<=0:
            raise ValueError('invalid evidence-dependent action cost')
        self.quiet_weight=quiet_weight;self.active_weight=active_weight;self.evidence_scale=evidence_scale
        kwargs['move_weight']=quiet_weight
        super().__init__(*args,**kwargs)
    def reset(self):
        super().reset();self.move_weight=self.quiet_weight
    def to_config(self):
        return dict(super().to_config(),move_weight=self.quiet_weight,action_cost='historical_evidence_blend',
            quiet_weight=self.quiet_weight,active_weight=self.active_weight,evidence_scale=self.evidence_scale)
    def feedback_state(self,current,measurement,dt):
        state=super().feedback_state(current,measurement,dt)
        gain=max(0.,self.pulse_log[-1]['fit_gain'])
        confidence=gain/(gain+self.evidence_scale*self.noise_std**2)
        self.move_weight=(1-confidence)*self.quiet_weight+confidence*self.active_weight
        return state
    def command(self,reference,measurement,dt):
        u=super().command(reference,measurement,dt)
        self._observer_log[-1]['effective_move_weight']=self.move_weight
        return u
