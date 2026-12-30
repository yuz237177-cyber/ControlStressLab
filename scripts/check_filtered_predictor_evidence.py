"""Independent nominal-model residual and PID recursion; no product imports."""
import hashlib,json,math,sys
from pathlib import Path
import numpy as np
import check_compensation_evidence as core
BaseOracle=core.Oracle

class FilteredOracle(BaseOracle):
    def __init__(self,p,dt,delay,adrc=False):
        super().__init__(p,dt,delay,adrc);self.smith='smith_filter_s' in p
        self.nominal=None;self.nominal_history=[];self.residual=0.

    def request(self,reference,measurement):
        if not self.smith:return super().request(reference,measurement)
        integral,previous,derivative,rprevious,rderivative=self.i,self.prev,self.der,self.rprev,self.rder
        super().request(reference,measurement)  # Independent DOB correction only.
        p=self.p
        if self.nominal is None:self.nominal=np.array([measurement,0.]);self.nominal_history=[measurement]*self.delay
        nominal_past=self.nominal_history[0] if self.delay else self.nominal[0]
        innovation=measurement-nominal_past if self.k>=self.delay else 0.
        a=math.exp(-self.dt/p['smith_filter_s']) if p['smith_filter_s'] else 0.
        self.residual=a*self.residual+(1-a)*innovation
        original=(1-p['prediction_weight'])*measurement+p['prediction_weight']*self.estimate[0]
        weight=p['smith_prediction_weight'];feedback=(1-weight)*original+weight*(self.nominal[0]+self.residual)
        alpha=math.exp(-self.dt/p['derivative_filter_s']) if p['derivative_filter_s'] else 0.
        self.error=reference-feedback
        self.der=alpha*derivative+(1-alpha)*(0. if previous is None else (feedback-previous)/self.dt)
        self.rder=alpha*rderivative+(1-alpha)*(0. if rprevious is None else (reference-rprevious)/self.dt)
        self.pending=integral+p['ki']*self.error*self.dt;self.prev=feedback;self.rprev=reference
        self.requested=p['kp']*(p['beta']*reference-feedback)+self.pending-p['kd']*self.der+p['reference_feedforward_gain']*reference+p['derivative_reference_weight']*p['kd']*self.rder-p['dob_gain']*self.estimate[2]
        return float(self.requested)

    def commit(self,u):
        if not self.smith:return super().commit(u)
        current=self.nominal[0];super().commit(u)
        self.nominal_history.append(current)
        if len(self.nominal_history)>self.delay:self.nominal_history.pop(0)
        self.nominal=self.a[:2,:2]@self.nominal+self.b[:2]*u

    def load(self,values):
        if not self.smith:return super().load(values)
        n=3+self.delay;super().load(values[:-n]);tail=values[-n:]
        self.nominal=np.array(tail[:2]);self.nominal_history=list(tail[2:2+self.delay]);self.residual=tail[-1]

    def pack(self):
        result=super().pack()
        return result+list(self.nominal)+self.nominal_history+[self.residual] if self.smith else result

core.Oracle=FilteredOracle

def main(root):
    output=root/'independent-audit.json'
    if output.exists():raise FileExistsError(output)
    if not (root.parent/'recovery-receipt.json').exists():return core.main(root)
    from check_tuning_evidence import identity
    recovered=root/'development-recovered';plan=core.read(root.parent/'plan.json')
    records=core.read(recovered/'results.json');planned={c['input_sha256'] for c in plan['training']}
    assert len(records)==400 and {r['stimulus_sha256'] for r in records}==planned
    for r in records:
        assert identity(core.read(recovered/r['input_file'])['payload'])==r['stimulus_sha256']
    result=dict(passed=True,stages={'development-recovered':core.audit_stage(recovered)},total_runs=400,
        models=core.audit_models(root),excluded_stage='development',excluded_reason='Retained invalid duplicate-label batch; see data-incident.json',
        total_executions_including_invalid_batch=800,scope='Independent recursion, actuator/AW, observer, physical replay, raw metrics, input identity and complete matrices; recovered batch only')
    output.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))

if __name__=='__main__':main(Path(sys.argv[1]))
