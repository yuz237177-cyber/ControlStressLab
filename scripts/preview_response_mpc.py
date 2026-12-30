"""Research-only temporal ablations of the light guard. No trial metadata is used."""
from preview_evidence_guard_mpc import PreviewEvidenceGuardMPC


class PreviewResponseMPC(PreviewEvidenceGuardMPC):
    def __init__(self,*args,response_mode,**kwargs):
        if response_mode not in (52,53,54,55):
            raise ValueError('Unsupported response mode')
        self.response_mode=response_mode
        super().__init__(*args,**kwargs)

    def reset(self):
        super().reset()
        self.first_cue=None

    def command(self,reference,measurement,dt):
        self.below_target=measurement<reference
        return super().command(reference,measurement,dt)

    def intervention(self,code,residual,previous,enabled):
        prior,boost=super().intervention(code,residual,previous,enabled)
        if boost and code==45:
            if self.first_cue is None:
                self.first_cue=self.k
            age=self.k-self.first_cue
            allowed={52:False,53:age==0,54:age<10,55:self.below_target}[self.response_mode]
            if not allowed:
                boost=0.
        return prior,boost

    def to_config(self):
        return dict(super().to_config(),response_mode=self.response_mode)
