"""Independent sampled controller/state audit. No product imports; Python 3.9."""
import csv,hashlib,json,math,sys
from functools import lru_cache
from pathlib import Path
import numpy as np
from scipy.signal import cont2discrete,dlsim

def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))

@lru_cache(maxsize=512)
def observer(mass,damping,stiffness,bandwidth,dt):
    a=np.array([[0.,1.,0.],[-stiffness/mass,-damping/mass,1./mass],[0.,0.,0.]])
    b=np.array([[0.],[1./mass],[0.]])
    ad,bd,_,_,_=cont2discrete((a,b,np.array([[1.,0.,0.]]),np.zeros((1,1))),dt)
    # Dual Ackermann construction; independent of product pole-placement call.
    f=ad.T;g=np.array([[1.],[0.],[0.]])
    controllability=np.column_stack((g,f@g,f@f@g))
    wanted=np.exp(-bandwidth*dt*np.array([.8,1.,1.2]));poly=np.poly(wanted)
    polynomial=np.linalg.matrix_power(f,3)+poly[1]*(f@f)+poly[2]*f+poly[3]*np.eye(3)
    k=(np.array([0.,0.,1.])@np.linalg.inv(controllability)@polynomial).reshape(3)
    return ad,bd[:,0],np.linalg.solve(ad,k)

class Oracle:
    def __init__(self,p,dt,delay,adrc=False):
        self.p=p;self.dt=dt;self.delay=delay;self.adrc=adrc;self.k=0;self.i=self.der=self.rder=self.lag=0.
        self.prev=self.rprev=None;self.z=None;self.history=[];self.last=0.;self.eso=np.zeros(3)
        self.dob='dob_bandwidth' in p;self.lead='lead_time_s' in p
        if self.dob:self.a,self.b,self.l=observer(p['nominal_mass'],p['nominal_damping'],p['nominal_stiffness'],p['dob_bandwidth'],dt)

    def request(self,r,y):
        p=self.p;dt=self.dt
        if self.adrc:
            if self.z is None:self.eso[0]=y;self.z=np.zeros(3)
            z1,z2,z3=self.eso;wo=p['observer_bandwidth'];wc=p['control_bandwidth'];e=y-z1
            self.eso=np.array([z1+dt*(z2+3*wo*e),z2+dt*(z3+p['b0']*self.last+3*wo**2*e),z3+dt*wo**3*e])
            return (wc**2*(r-self.eso[0])-2*wc*self.eso[1]-self.eso[2])/p['b0']
        feedback=y;comp=0.
        if self.dob:
            if self.z is None:self.z=np.array([y,0.,0.])
            self.post=self.z+self.l*(y-self.z[0]) if self.k>=self.delay else self.z.copy()
            predicted=self.post.copy()
            for u in self.history:predicted=self.a@predicted+self.b*u
            self.estimate=predicted;feedback=(1-p['prediction_weight'])*y+p['prediction_weight']*predicted[0]
            comp=p['dob_gain']*predicted[2]
        self.error=r-feedback
        alpha=math.exp(-dt/p['derivative_filter_s']) if p['derivative_filter_s'] else 0.
        self.der=alpha*self.der+(1-alpha)*(0. if self.prev is None else (feedback-self.prev)/dt)
        self.rder=alpha*self.rder+(1-alpha)*(0. if self.rprev is None else (r-self.rprev)/dt)
        if p['ki']==0:self.i=0.
        self.pending=self.i+p['ki']*self.error*dt
        raw=p['kp']*(p.get('beta',1.)*r-feedback)+self.pending-p['kd']*self.der+p.get('reference_feedforward_gain',0.)*r+p.get('derivative_reference_weight',0.)*p['kd']*self.rder
        self.prev=feedback;self.rprev=r;self.requested=raw-comp
        if self.lead:
            ratio=p['lead_time_s']/p['lag_time_s'];self.requested=ratio*raw+(1-ratio)*self.lag
            a=math.exp(-dt/p['lag_time_s']);self.pending_lag=a*self.lag+(1-a)*raw
        return float(self.requested)

    def commit(self,u):
        p=self.p
        if self.adrc:self.last=u;return
        if p.get('anti_windup',False) and p.get('anti_windup_tracking_s',0.):self.i=self.pending+self.dt/p['anti_windup_tracking_s']*(u-self.requested)
        elif not (p.get('anti_windup',False) and self.error*(self.requested-u)>0):self.i=self.pending
        if self.lead:self.lag=self.pending_lag
        if self.dob:
            if self.k>=self.delay:self.z=self.a@self.post+self.b*(self.history[0] if self.delay else u)
            self.history.append(u)
            if len(self.history)>self.delay:self.history.pop(0)
            self.k+=1

    def load(self,values):
        if self.adrc:self.eso=np.array(values[:3]);self.last=values[3];self.z=np.zeros(3);return
        self.i,self.prev,self.der,self.rprev,self.rder=values[:5];index=5
        if self.dob:self.z=np.array(values[index:index+3]);index+=3;self.history=list(values[index:index+self.delay]);self.k=self.delay
        if self.lead:self.lag=values[-1]

    def pack(self):
        if self.adrc:return list(self.eso)+[self.last]
        values=[self.i,self.prev,self.der,self.rprev,self.rder]
        if self.dob:values+=list(self.z)+self.history
        if self.lead:values+=[self.lag]
        return values

@lru_cache(maxsize=256)
def physical(mass,damping,stiffness,dt):
    return cont2discrete((np.array([[0.,1.],[-stiffness/mass,-damping/mass]]),np.array([[0.],[1./mass]]),np.array([[1.,0.]]),np.zeros((1,1))),dt)

def audit_stage(folder):
    from check_tuning_evidence import identity
    assert read(folder/'status.json')['artifacts_complete']
    for name,h in read(folder/'checksums.json').items():assert hashlib.sha256((folder/name).read_bytes()).hexdigest()==h,name
    records=read(folder/'results.json');largest=0.;control_error=0.;obs_error=0.
    for key in ('case_id','trace_file','observer_file'):
        values=[r[key] for r in records if key in r]
        assert len(set(values))==len(values),(folder.name,'duplicate evidence identity',key)
    for r in records:
        with (folder/r['trace_file']).open(encoding='utf-8',newline='') as stream:
            rows=[{k:float(v) if v else None for k,v in row.items() if k not in ('action_taken','transition_completed')} for row in csv.DictReader(stream)]
        p={k:v for k,v in r['controller'].items() if k not in ('sampling','type','params_recorded')}
        payload=read(folder/r['input_file'])['payload'];dt=payload['dt_s'];delay=round(payload['measurement_delay_s']/dt)
        assert identity(payload)==r['stimulus_sha256'],(r['case_id'],'physical input identity')
        assert hashlib.sha256((folder/r['input_file']).read_bytes()).hexdigest()==r['input_sha256']
        assert hashlib.sha256((folder/r['trace_file']).read_bytes()).hexdigest()==r['trace_file_sha256']
        oracle=Oracle(p,dt,delay,r['controller_name']=='LADRC')
        logged=[]
        if 'observer_file' in r:
            with (folder/r['observer_file']).open(encoding='utf-8',newline='') as stream:logged=list(csv.DictReader(stream))
        for k,row in enumerate(rows):
            available=rows[k-delay]['output']+payload['noise'][k-delay] if k>=delay else payload['plant']['initial_output']
            assert math.isclose(row['measurement'],available,abs_tol=1e-11,rel_tol=1e-10)
            assert row['reference']==payload['reference'][k] and row['disturbance']==payload['disturbance'][k]
            if row['applied_input'] is None:continue
            request=oracle.request(row['reference'],row['measurement']);error=abs(request-row['requested_input']);control_error=max(control_error,error)
            assert error<1e-7*(1+abs(request)),(r['case_id'],k,error)
            # This is a recorded-sensor/input audit. Verify the actuator map
            # independently, then condition memory on the actual recorded input.
            # Recirculating a rounded independent request as a new plant input
            # while retaining the old measured output is not the recorded system.
            applied=max(-r['input_limit'],min(r['input_limit'],row['requested_input']))
            assert math.isclose(applied,row['applied_input'],abs_tol=1e-12,rel_tol=1e-12),(folder.name,r['case_id'],k)
            if logged:
                for i,name in enumerate(('estimated_output','estimated_velocity','estimated_disturbance')):
                    delta=abs(float(logged[k][name])-oracle.estimate[i]);obs_error=max(obs_error,delta)
                    assert delta<1e-7*(1+abs(oracle.estimate[i])),(r['case_id'],k,name,delta)
            # Conditional AW uses the verified exact actuator request/applied
            # pair; a 1e-15 independent roundoff must not create saturation.
            oracle.requested=row['requested_input']
            oracle.commit(row['applied_input'])
        assert r['metrics']['status']=='completed'
        plant=payload['plant'];system=physical(plant['mass_kg'],plant['damping_N_s_m'],plant['stiffness_N_m'],dt)
        u=np.array([(row['applied_input'] or 0.)+row['disturbance'] for row in rows])
        y=dlsim(system,u,x0=[plant['initial_output'],plant['initial_velocity_m_s']])[1][:,0]
        error=float(max(abs(y-np.array([row['output'] for row in rows]))));largest=max(largest,error);assert error<1e-8
        window=[x for x in rows if x['time_s']>=r['scenario']['evaluation_start_s']-1e-12 and x['interval_s']>0]
        span=sum(x['interval_s'] for x in window)
        metrics=dict(normalized_rmse=math.sqrt(sum((x['reference']-x['output'])**2*x['interval_s'] for x in window)/span)/r['reference_scale'],
            saturation_fraction=sum(x['interval_s'] for x in window if abs(x['requested_input']-x['applied_input'])>1e-10)/span,
            input_variation_rate=sum(abs(b['applied_input']-a['applied_input']) for a,b in zip(window,window[1:]))/(r['input_limit']*(r['scenario']['duration_s']-r['scenario']['evaluation_start_s'])))
        for key,value in metrics.items():assert math.isclose(value,r['metrics'][key],abs_tol=1e-11,rel_tol=1e-10),(r['case_id'],key,value,r['metrics'][key])
        thresholds=read(folder/'config.json')['active']['thresholds']
        expected=any(metrics[m]>thresholds[t] for t,m in (('error_max','normalized_rmse'),('saturation_max','saturation_fraction'),('variation_max','input_variation_rate')))
        assert expected==bool(r['issues'])
    return dict(records=len(records),max_controller_error=control_error,max_observer_error=obs_error,max_physical_replay_error=largest,passed=True)

def independent_matrix(model,physical_definition):
    p=model['parameters'];dt=model['dt_s'];delay=model['delay_samples'];adrc=model['controller']=='LADRC'
    system=physical(physical_definition['mass_kg'],physical_definition['damping_N_s_m'],physical_definition['stiffness_N_m'],dt)
    a,b=system[:2];n=len(model['closed']['A'])
    def step(state):
        oracle=Oracle(p,dt,delay,adrc);oracle.load(state[2+delay:]);y=state[2] if delay else state[0]
        u=oracle.request(0.,y);oracle.commit(u)
        result=list(a@state[:2]+b[:,0]*u)
        if delay:result+=list(state[3:2+delay])+[state[0]]
        return np.array(result+oracle.pack())
    return np.column_stack([step(np.eye(n)[i]) for i in range(n)])

def audit_models(root):
    entries=read(root/'linear-models.json')['entries'];maximum=0.
    for entry in entries:
        a=independent_matrix(entry['model'],entry['plant']);expected=np.array(entry['model']['closed']['A'])
        difference=float(max(abs(a-expected).ravel()));maximum=max(maximum,difference)
        assert difference<1e-7*(1+float(max(abs(expected).ravel()))),difference
        assert max(abs(np.linalg.eigvals(a)))<1-1e-8
    return dict(models=len(entries),max_matrix_difference=maximum,passed=True)

def main(root):
    output=root/'independent-audit.json'
    if output.exists():raise FileExistsError(output)
    stages={}
    for folder in root.iterdir():
        if folder.is_dir() and (folder/'manifest.json').exists():stages[folder.name]=audit_stage(folder)
    model_result=None
    if (root/'linear-models.json').exists():
        model_result=audit_models(root)
    result=dict(passed=True,stages=stages,total_runs=sum(x['records'] for x in stages.values()),models=model_result,
        scope='independent controller recursion conditioned on verified recorded actuator input/AW branch, observer estimates, metrics, held-input physical replay and uncancelled linear state matrix; not hardware/global stability')
    output.write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8');print(json.dumps(result))

if __name__=='__main__':
    if sys.argv[2:]==['models']:
        root=Path(sys.argv[1]);result=audit_models(root);output=root/'linear-audit.json'
        if output.exists():raise FileExistsError(output)
        output.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))
    else:main(Path(sys.argv[1]))
