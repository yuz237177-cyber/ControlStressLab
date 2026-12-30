"""Independent SciPy physical ZOH and explicit PID state-step pole screening replay."""
import argparse
from copy import deepcopy
import json
import math
from pathlib import Path
import numpy as np
import scipy
from scipy.signal import cont2discrete


def internal(mass,delay,params,dt,physical):
    a=np.array([[0.,1.],[-physical["stiffness_N_m"]/mass,-physical["damping_N_s_m"]/mass]])
    b=np.array([[0.],[1./mass]])
    ad,bd,_,_,_=cont2discrete((a,b,np.array([[1.,0.]]),np.zeros((1,1))),dt)
    alpha=math.exp(-dt/params["derivative_filter_s"]);n=5+delay
    def step(state):
        y=state[5] if delay else state[0]
        integral=state[2]-params["ki"]*dt*y
        derivative=alpha*state[4]+(1-alpha)*(y-state[3])/dt
        u=-params["kp"]*y+integral-params["kd"]*derivative
        following=list(ad@state[:2]+bd[:,0]*u)+[integral,y,derivative]
        if delay:following+=list(state[6:])+[state[0]]
        return following
    return np.column_stack([step(column) for column in np.eye(n)])


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--search",type=Path,required=True);p.add_argument("--output",type=Path,required=True);args=p.parse_args()
    read=lambda name:json.loads((args.search/name).read_text(encoding="utf8"))
    screen=read("stability-screen.json");selection=read("selection.json");base=selection["active"]["base"]
    compared=0;max_error=0.;selected_radius=0.;selected=selection["candidate"]["parameters"]
    for entry in screen["candidates"]:
        if not entry["passed"]:continue
        params=entry["parameters"]
        for point in entry["points"]:
            matrix=internal(point["mass"],round(point["delay_s"]/base["conditions"]["dt_s"]),params,base["conditions"]["dt_s"],base["plant"])
            radius=float(max(abs(np.linalg.eigvals(matrix))));error=abs(radius-point["radius"])
            assert radius<1.-1e-8 and error<1e-8,(radius,error)
            compared+=1;max_error=max(max_error,error)
            if all(selected[k]==params[k] for k in ("kp","ki","kd","derivative_filter_s")):selected_radius=max(selected_radius,radius)
    assert compared==64*80
    result=dict(passed=True,numpy=np.__version__,scipy=scipy.__version__,matrices_compared=compared,max_radius_difference=max_error,
        selected_worst_spectral_radius=selected_radius,
        scope="independent physical coordinate ZOH plus PID state stepping on a finite unsaturated grid; no continuous-domain or nonlinear robustness guarantee")
    args.output.write_text(json.dumps(result,indent=2),encoding="utf8");print(json.dumps(result))

if __name__=="__main__":main()
