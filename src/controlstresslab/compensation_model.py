"""Uncancelled linear branch of the actual sampled compensation controller."""
from copy import deepcopy
import numpy as np
from scipy.linalg import expm
from .benchmark_design import controller_for


PID_STATES=("_integral","_previous_measurement","_derivative","_previous_reference","_reference_derivative")

def linearize(base,name="PID_aw"):
    if base["model"]!="second_order":raise ValueError("compensation model is defined for second_order")
    dt=base["conditions"]["dt_s"];delay=round(base["conditions"]["measurement_delay_s"]/dt)
    if delay>128:raise ValueError("at most 128 delayed samples")
    params=deepcopy(next(x["parameters"] for x in base["controllers"] if x["name"]==name))
    p=base["plant"];a=np.array([[0.,1.],[-p["stiffness_N_m"]/p["mass_kg"],-p["damping_N_s_m"]/p["mass_kg"]]])
    block=np.zeros((3,3));block[:2,:2]=a;block[1,2]=1/p["mass_kg"]
    zoh=expm(block*dt);ad=zoh[:2,:2];bd=zoh[:2,2]
    dob="dob_bandwidth" in params;lead="lead_time_s" in params;adrc=name=="LADRC";smith='smith_filter_s' in params
    labels=["plant_output","plant_velocity"]+[f"measured_history_{i}" for i in range(delay)]
    core=("_z1","_z2","_z3","_last_applied") if adrc else PID_STATES
    labels+=list(core)
    if dob:labels+=["observer_output","observer_velocity","observer_disturbance"]+[f"applied_history_{i}" for i in range(delay)]
    if lead:labels+=["lead_lag_filter"]
    if smith:labels+=['smith_model_output','smith_model_velocity']+[f'smith_output_history_{i}' for i in range(delay)]+['smith_filtered_residual']
    size=len(labels)
    def step(state,inputs):
        ref,disturbance,noise=inputs;controller=controller_for(name,params);controller.reset()
        if dob:controller.configure_sampling(dt,delay*dt);controller._initialized=True;controller._sample_index=delay
        if adrc:controller._initialized=True
        index=2+delay
        for key,value in zip(core,state[index:index+len(core)]):setattr(controller,key,float(value))
        index+=len(core)
        if dob:
            controller._observer=np.array(state[index:index+3]);index+=3
            controller._history=list(state[index:index+delay]);index+=delay
        if lead:controller._lag_state=float(state[index])
        if smith:
            controller._smith_initialized=True;controller._smith_state=np.array(state[index:index+2]);index+=2
            controller._smith_history=list(state[index:index+delay]);index+=delay;controller._smith_residual=float(state[index])
        measurement=state[2] if delay else state[0]+noise
        requested=controller.command(ref,float(measurement),dt);controller.observe_applied(requested)
        result=list(ad@state[:2]+bd*(requested+disturbance))
        if delay:result+=list(state[3:2+delay])+[state[0]+noise]
        result+=[getattr(controller,key) for key in core]
        if dob:result+=controller._observer.tolist()+controller._history
        if lead:result+=[controller._lag_state]
        if smith:result+=controller._smith_state.tolist()+controller._smith_history+[controller._smith_residual]
        return np.array(result),np.array([state[0],requested])
    a=np.empty((size,size));c=np.empty((2,size));b=np.empty((size,3));d=np.empty((2,3))
    for i in range(size):
        basis=np.zeros(size);basis[i]=1.;a[:,i],c[:,i]=step(basis,np.zeros(3))
    for i in range(3):
        basis=np.zeros(3);basis[i]=1.;b[:,i],d[:,i]=step(np.zeros(size),basis)
    return dict(compiler="compensation-step-1.0",controller=name,parameters=params,dt_s=dt,delay_samples=delay,
        state_labels=labels,closed=dict(A=a.tolist(),B=b.tolist(),C=c.tolist(),D=d.tolist()),
        plant=dict(A=ad.tolist(),B=np.column_stack((bd,bd)).tolist(),C=[1.,0.]),
        input_order=["reference","disturbance","measurement_noise_before_delay"],output_order=["true_output","requested_input"],
        assumptions="complete steady linear branch, known fixed sample age, unsaturated, zero-deviation initialized histories; startup separately simulated")


def channels(model,omega):
    w=np.atleast_1d(omega);a=np.array(model["closed"]["A"]);b=np.array(model["closed"]["B"]);c=np.array(model["closed"]["C"]);d=np.array(model["closed"]["D"])
    z=np.exp(1j*w*model["dt_s"])
    values=np.einsum('ij,wjk->wik',c,np.linalg.solve(z[:,None,None]*np.eye(len(a))-a,np.broadcast_to(b,(len(w),*b.shape))))+d
    t=-values[:,0,2];s=1-t
    with np.errstate(divide="ignore",invalid="ignore"):
        loop=t/s
    # Legacy phase-unwrapping helper only: remove/reapply the explicit delay
    # phase algebraically. This does not rebuild a zero-delay predictor or
    # establish robustness to changing/unknown sensor latency.
    return dict(S=s,T=t,L=loop,Y_R=values[:,0,0],Y_D=values[:,0,1],Y_N=values[:,0,2],U_N=values[:,1,2],
        loop_without_delay=loop*np.exp(1j*w*model["dt_s"]*model["delay_samples"]))
