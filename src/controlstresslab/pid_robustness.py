"""Numerical S/T peak observations for the compiled, fixed-delay PID loop."""
import math
import numpy as np
from scipy.optimize import minimize_scalar


def sensitivity_values(model, theta):
    """theta in rad/sample; DC uses the complete stable closed-state model."""
    t=np.atleast_1d(np.asarray(theta,dtype=float))
    if not np.all(np.isfinite(t)) or np.any(t<0) or np.any(t>math.pi):
        raise ValueError("frequency must lie in [0, pi] rad/sample")
    if model.get("compiler")=="compensation-step-1.0":
        from .compensation_model import channels
        result=channels(model,t/model["dt_s"])
        return result["S"],result["T"]
    p=model["parameters"];dt=model["dt_s"]
    a=np.asarray(model["plant"]["A"]);b=np.asarray(model["plant"]["B"]);c=np.asarray(model["plant"]["C"])
    s=np.empty(len(t),complex);complement=s.copy()
    positive=t>0
    q=np.exp(-1j*t[positive]);z=1/q
    plant=(np.linalg.solve(z[:,None,None]*np.eye(len(a))-a,np.broadcast_to(b,(len(z),*b.shape)))[:, :,0]@c)
    alpha=math.exp(-dt/p["derivative_filter_s"]) if p["derivative_filter_s"] else 0.
    cy=p["kp"]+p["ki"]*dt/(1-q)+p["kd"]*(1-alpha)*(1-q)/(dt*(1-alpha*q))
    loop=plant*cy*q**model["delay_samples"]
    s[positive]=1/(1+loop);complement[positive]=loop*s[positive]
    if np.any(~positive):
        closed=model["closed"];ac=np.asarray(closed["A"]);bc=np.asarray(closed["B"]);cc=np.asarray(closed["C"]);dc=np.asarray(closed["D"])
        response=cc@np.linalg.solve(np.eye(len(ac))-ac,bc)+dc
        yn=response[model["output_order"].index("true_output"),model["input_order"].index("measurement_noise_before_delay")]
        complement[~positive]=-yn;s[~positive]=1+yn
    if not np.all(np.isfinite(s)) or not np.all(np.isfinite(complement)):
        raise ValueError("nonfinite frequency response")
    return s,complement


def sensitivity_peaks(model,grid_size=1025):
    """Scan both log and linear grids and refine all observed local maxima.

    This is an observation, not a certified H-infinity upper bound. Requires
    the model produced by frequency_model.compile_model, including its noise
    location. Internal stability is checked before reporting peaks.
    """
    if type(grid_size) is not int or not 65<=grid_size<=16385:
        raise ValueError("grid_size must be an integer between 65 and 16385")
    a=np.asarray(model["closed"]["A"]);rho=float(max(abs(np.linalg.eigvals(a))))
    if not rho<1-1e-8:raise ValueError("complete internal model must be strictly Schur stable")
    grid=np.unique(np.r_[0.,np.geomspace(1e-7,math.pi,grid_size),np.linspace(0,math.pi,grid_size)])
    values=sensitivity_values(model,grid);result={}
    for index,name in enumerate(("S","T")):
        magnitude=np.abs(values[index]);coarse=int(np.argmax(magnitude))
        peaks=[dict(theta_rad_sample=float(grid[i]),value=float(magnitude[i]),location="endpoint" if i in (0,len(grid)-1) else "grid") for i in (0,coarse,len(grid)-1)]
        refinements=[]
        for i in range(1,len(grid)-1):
            if magnitude[i]>=magnitude[i-1] and magnitude[i]>=magnitude[i+1] and (magnitude[i]>magnitude[i-1] or magnitude[i]>magnitude[i+1]):
                solved=minimize_scalar(lambda x:-abs(sensitivity_values(model,[x])[index][0]),bounds=(grid[i-1],grid[i+1]),method="bounded",options={"xatol":1e-12})
                refinements.append(dict(success=bool(solved.success),evaluations=int(solved.nfev),bracket=[float(grid[i-1]),float(grid[i+1])]))
                if not solved.success:raise ValueError("peak refinement did not converge")
                peaks.append(dict(theta_rad_sample=float(solved.x),value=float(-solved.fun),location="refined"))
        best=max(peaks,key=lambda x:x["value"])
        result[name]=dict(**best,omega_rad_s=best["theta_rad_sample"]/model["dt_s"],grid_max=float(magnitude[coarse]),refinements=refinements)
    return dict(peaks=result,spectral_radius=rho,grid_size_per_spacing=grid_size,unique_grid_points=len(grid),
                theta_range_rad_sample=[0.,math.pi],scope="numerically observed maxima; fixed delay, unsaturated; not a certified all-frequency bound")
