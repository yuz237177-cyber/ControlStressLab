"""C34 with an optional late-onset innovation guard. Research only."""
import numpy as np
from preview_width_window_mpc import PreviewWidthWindowMPC


class PreviewEvidenceGuardMPC(PreviewWidthWindowMPC):
    def __init__(self,*args,light_arm,heavy_arm,**kwargs):
        if not all(type(i) is int and 40<=i<=51 for i in (light_arm,heavy_arm)):
            raise ValueError('Unknown evidence guard')
        self.light_arm=light_arm
        self.heavy_arm=heavy_arm
        super().__init__(*args,**kwargs)

    def reset(self):
        super().reset()
        self.guard_arm=40
        self.guard_boost=0.
        self.guard_height=0.

    @staticmethod
    def intervention(code,residual,previous,enabled):
        paired=min(abs(residual),abs(previous))>=.008 and residual*previous>0.
        corroborated=paired or abs(residual)>=.020
        prior=.97 if enabled and code>=46 and not corroborated else .1
        boost=(0.,.020,.045)[(code-40)%6//2] if enabled and residual<=-.010 else 0.
        return prior,boost

    def feedback_state(self,current,measurement,dt):
        m=self.masses[self.index]
        arm=40
        if self.delay==5 and self.reserve_active:
            arm=self.light_arm if m<=.8 else self.heavy_arm if m>=1.5 else 40
        self.guard_arm=arm
        self.guard_height=(.006 if m<=.8 else .014) if arm%2 else 0.
        j=self.k-self.delay
        past=recent=0.
        if arm!=40 and j>0:
            recent=float(measurement-self.open_outputs[j][self.index])
            past=float(self.measurements[j-1]-self.open_outputs[j-1][self.index])
        deadline=round((self.latest_onset_s+2*self.reserve_half_span_s)/dt)
        enabled=arm!=40 and self.k<=deadline and self._confirmation<self.reserve_confirmation_samples
        prior,self.guard_boost=self.intervention(arm,recent,past,enabled)
        saved=self.no_pulse_prior
        try:
            self.no_pulse_prior=prior
            state=super().feedback_state(current,measurement,dt)
        finally:
            self.no_pulse_prior=saved
        self.posterior_log[-1].update(guard_arm=arm,guard_residual=recent,guard_prior=prior,
                                     guard_boost=self.guard_boost,guard_enabled=bool(enabled))
        return state

    def _extra(self,positions):
        base=super()._extra(positions)
        if self.guard_height and not self.withdrawn:
            distance=abs(positions*self.dt-self.latest_onset_s)
            z=np.clip(distance/(3*self.reserve_half_span_s),0.,1.)
            base=base+self.guard_height*np.cos(np.pi*.5*z)**2*(z<1.)
        return base+self.guard_boost

    def to_config(self):
        return dict(super().to_config(),light_arm=self.light_arm,heavy_arm=self.heavy_arm,
                    guard_mass_limits=[.8,1.5],guard_min_delay=5,guard_prior_pair=[.1,.97],
                    guard_thresholds_m=[.008,.020,-.010],guard_heights_m=[.006,.014],
                    guard_cues_m=[0.,.020,.045],guard_prior_uses_arrived_measurements=True)
