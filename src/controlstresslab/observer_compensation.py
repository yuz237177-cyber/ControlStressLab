"""Causal nominal-model disturbance observation with known fixed sample age.

Engineering sampled implementation, not a reproduction of a published theorem.
Only delayed output and actually applied input enter the observer.
"""
from dataclasses import dataclass,field
from functools import lru_cache
import math
import numpy as np
from scipy.linalg import expm
from scipy.signal import place_poles
from .extended_controllers import TwoDOFFeedforwardPID


@lru_cache(maxsize=512)
def observer_matrices(mass,damping,stiffness,bandwidth,dt,delay):
    a=np.array([[0.,1.,0.],[-stiffness/mass,-damping/mass,1./mass],[0.,0.,0.]])
    b=np.array([0.,1./mass,0.]);block=np.zeros((4,4));block[:3,:3]=a;block[:3,3]=b
    sampled=expm(block*dt);ad=sampled[:3,:3];bd=sampled[:3,3]
    poles=np.exp(-bandwidth*dt*np.array([.8,1.,1.2]))
    injection=place_poles(ad.T,np.array([[1.],[0.],[0.]]),poles).gain_matrix.T[:,0]
    gain=np.linalg.solve(ad,injection)
    # posterior correction followed by A: A(I-LC) has the assigned poles.
    prediction=np.linalg.matrix_power(ad,delay)
    history=np.column_stack([np.linalg.matrix_power(ad,delay-1-i)@bd for i in range(delay)]) if delay else np.empty((3,0))
    for value in (ad,bd,gain,prediction,history):value.setflags(write=False)
    return ad,bd,gain,prediction,history


@dataclass
class PredictiveDOBPID(TwoDOFFeedforwardPID):
    dob_bandwidth: float = 4.
    dob_gain: float = 1.
    prediction_weight: float = 1.
    nominal_mass: float = 1.
    nominal_damping: float = .6
    nominal_stiffness: float = 4.
    _observer: np.ndarray = field(default_factory=lambda:np.zeros(3),init=False,repr=False)
    _history: list = field(default_factory=list,init=False,repr=False)
    _sample_index: int = field(default=0,init=False,repr=False)
    _delay: int = field(default=0,init=False,repr=False)
    _dt: float = field(default=0.,init=False,repr=False)
    _initialized: bool = field(default=False,init=False,repr=False)
    _posterior: np.ndarray = field(default_factory=lambda:np.zeros(3),init=False,repr=False)
    _current_estimate: np.ndarray = field(default_factory=lambda:np.zeros(3),init=False,repr=False)
    _compensation: float = field(default=0.,init=False,repr=False)
    _observer_log: list = field(default_factory=list,init=False,repr=False)

    def __post_init__(self):
        super().__post_init__()
        values=(self.dob_bandwidth,self.dob_gain,self.prediction_weight,self.nominal_mass,self.nominal_damping,self.nominal_stiffness)
        if not all(math.isfinite(v) for v in values) or min(self.dob_bandwidth,self.nominal_mass,self.nominal_stiffness)<=0 or self.nominal_damping<0:
            raise ValueError("invalid nominal observer parameters")
        if not 0<=self.dob_gain<=1 or not 0<=self.prediction_weight<=1:raise ValueError("observer weights must lie in [0,1]")

    def reset(self):
        super().reset();self._observer=np.zeros(3);self._posterior=np.zeros(3);self._current_estimate=np.zeros(3)
        self._history=[];self._sample_index=0;self._dt=0.;self._initialized=False;self._compensation=0.;self._observer_log=[]

    def configure_sampling(self,dt_s,measurement_delay_s):
        if dt_s<=0 or measurement_delay_s<0 or abs(measurement_delay_s/dt_s-round(measurement_delay_s/dt_s))>1e-8:raise ValueError("observer requires fixed integer sample age")
        if self.dob_bandwidth*dt_s>.4+1e-12:raise ValueError("observer bandwidth exceeds declared sampling guard")
        self._dt=dt_s;self._delay=round(measurement_delay_s/dt_s)
        if self._delay>128:raise ValueError("observer supports at most 128 delayed samples")
        self._matrices=observer_matrices(self.nominal_mass,self.nominal_damping,self.nominal_stiffness,self.dob_bandwidth,dt_s,self._delay)

    def command(self,reference,measurement,dt):
        if not self._dt:self.configure_sampling(dt,0.)
        if abs(dt-self._dt)>1e-12:raise ValueError("sampling period changed without reconfiguration")
        if not self._initialized:
            self._observer=np.array([measurement,0.,0.]);self._initialized=True
        ad,bd,gain,predict,history=self._matrices
        if self._sample_index>=self._delay:
            self._posterior=self._observer+gain*(measurement-self._observer[0])
            self._current_estimate=predict@self._posterior+(history@self._history if self._delay else 0.)
        else:
            # Startup placeholder is not a newly arrived live sensor sample.
            self._posterior=self._observer.copy()
            estimate=self._observer.copy()
            for applied in self._history:estimate=ad@estimate+bd*applied
            self._current_estimate=estimate
        feedback=self.feedback_measurement(measurement)
        requested=super().command(reference,float(feedback),dt)
        self._compensation=self.dob_gain*float(self._current_estimate[2])
        self._requested=requested-self._compensation
        self._observer_log.append(dict(sample_index=self._sample_index,live_sample=self._sample_index>=self._delay,
            estimated_output=float(self._current_estimate[0]),estimated_velocity=float(self._current_estimate[1]),
            estimated_disturbance=float(self._current_estimate[2]),pid_measurement=float(feedback),compensation=self._compensation))
        return self._requested

    def feedback_measurement(self,measurement):
        return (1-self.prediction_weight)*measurement+self.prediction_weight*self._current_estimate[0]

    def observe_applied(self,applied):
        if not math.isfinite(applied):raise ValueError("applied input must be finite")
        super().observe_applied(applied)
        if self._sample_index>=self._delay:
            ad,bd,_,_,_=self._matrices
            aligned=self._history[0] if self._delay else applied
            self._observer=ad@self._posterior+bd*aligned
        self._history.append(float(applied))
        if len(self._history)>self._delay:self._history.pop(0)
        self._sample_index+=1


@dataclass
class FilteredSmithDOBPID(PredictiveDOBPID):
    """Filtered model residual at the sensor age; optional blend with old DOB.

    Nominal model sees applied input only. This engineering hybrid does not
    inherit a published predictor stability certificate.
    """
    smith_filter_s: float = .1
    smith_prediction_weight: float = 1.
    _smith_state: np.ndarray = field(default_factory=lambda:np.zeros(2),init=False,repr=False)
    _smith_history: list = field(default_factory=list,init=False,repr=False)
    _smith_residual: float = field(default=0.,init=False,repr=False)
    _smith_initialized: bool = field(default=False,init=False,repr=False)

    def __post_init__(self):
        super().__post_init__()
        if not math.isfinite(self.smith_filter_s) or self.smith_filter_s<0:raise ValueError('Smith filter time must be finite and nonnegative')
        if not math.isfinite(self.smith_prediction_weight) or not 0<=self.smith_prediction_weight<=1:raise ValueError('Smith prediction weight must lie in [0,1]')

    def reset(self):
        super().reset();self._smith_state=np.zeros(2);self._smith_history=[];self._smith_residual=0.;self._smith_initialized=False

    def feedback_measurement(self,measurement):
        old=super().feedback_measurement(measurement)
        if not self._smith_initialized:
            self._smith_state=np.array([measurement,0.]);self._smith_history=[float(measurement)]*self._delay;self._smith_initialized=True
        delayed=self._smith_history[0] if self._delay else self._smith_state[0]
        residual=measurement-delayed if self._sample_index>=self._delay else 0.
        a=math.exp(-self._dt/self.smith_filter_s) if self.smith_filter_s else 0.
        self._smith_residual=a*self._smith_residual+(1-a)*residual
        predicted=self._smith_state[0]+self._smith_residual
        return old if self.smith_prediction_weight==0 else (1-self.smith_prediction_weight)*old+self.smith_prediction_weight*predicted

    def command(self,reference,measurement,dt):
        result=super().command(reference,measurement,dt)
        self._observer_log[-1].update(smith_model_output=float(self._smith_state[0]),smith_filtered_residual=float(self._smith_residual),
                                     smith_feedback=float(self._smith_state[0]+self._smith_residual))
        return result

    def observe_applied(self,applied):
        current=float(self._smith_state[0]);super().observe_applied(applied)
        self._smith_history.append(current)
        if len(self._smith_history)>self._delay:self._smith_history.pop(0)
        a,b,_,_,_=self._matrices
        self._smith_state=a[:2,:2]@self._smith_state+b[:2]*applied


@dataclass
class LeadLagPID(TwoDOFFeedforwardPID):
    lead_time_s: float = .2
    lag_time_s: float = .1
    _lag_state: float = field(default=0.,init=False,repr=False)
    _pending_lag: float = field(default=0.,init=False,repr=False)

    def __post_init__(self):
        super().__post_init__()
        if not all(math.isfinite(v) and v>0 for v in (self.lead_time_s,self.lag_time_s)):raise ValueError("lead/lag times must be positive")

    def reset(self):
        super().reset();self._lag_state=self._pending_lag=0.

    def command(self,reference,measurement,dt):
        raw=super().command(reference,measurement,dt);ratio=self.lead_time_s/self.lag_time_s
        self._requested=ratio*raw+(1-ratio)*self._lag_state
        a=math.exp(-dt/self.lag_time_s);self._pending_lag=a*self._lag_state+(1-a)*raw
        return self._requested

    def observe_applied(self,applied):
        super().observe_applied(applied);self._lag_state=self._pending_lag
