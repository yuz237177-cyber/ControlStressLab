"""Post-hoc two-way attribution study on already scored logs. Never changes the sealed verdicts."""
from concurrent.futures import ProcessPoolExecutor
from collections import Counter
from statistics import median
import math
from study import OUT,ROOT,read,rows,save_csv,write,load_signal,sha,np,check
from detector import T,spectra
from independent import impulse


def refit(args):
    a,b,d,base_mass,original_lag,original_drag=args
    u=load_signal(b)[:,3]-load_signal(a)[:,3]
    ya=load_signal(a)[:,2]
    yb=load_signal(b)[:,2]
    gains=spectra()
    def respond(force):
        return np.fft.irfft(np.fft.rfft(force,n=1200)*gains,n=1200)[:,5:595]
    pred=respond(u)+ya[T+d]
    grid_id=round(400*base_mass)-200
    # Evaluate every candidate lag on exactly the same time indices.
    lag_values=np.array([np.mean((yb[T+j]-pred)**2,axis=1) if j!=d
                         else np.full(521,np.inf) for j in range(6)])
    lag,j=np.unravel_index(int(np.argmin(lag_values)),lag_values.shape)
    velocity=np.diff(yb[d:d+595])/.02
    v=respond(velocity)
    normal=yb[T+d]-pred
    drag=np.clip(-np.sum(v*normal,axis=1)/np.sum(v*v,axis=1),0,.6)
    err=np.mean((normal+drag[:,None]*v)**2,axis=1)
    q=int(err.argmin())
    ml,mf=(200+j)/400,(200+q)/400
    lag_rms=float(np.sqrt(lag_values[lag,j]))*1000
    drag_rms=float(np.sqrt(err[q]))*1000
    assert abs(1000*math.sqrt(np.min(lag_values[:,grid_id]))-original_lag)<1e-7
    assert abs(1000*math.sqrt(err[grid_id])-original_drag)<1e-7
    assert lag_rms<=original_lag+1e-7 and drag_rms<=original_drag+1e-7
    # Numerically check the selected pair of fits with the independent impulse recurrence.
    rl=yb[T+lag]-ya[T+d]-np.convolve(u,impulse(ml))[T]
    rf=yb[T+d]-ya[T+d]-np.convolve(u,impulse(mf))[T]+drag[q]*np.convolve(velocity,impulse(mf))[T]
    for expected,r in [(lag_rms,rl),(drag_rms,rf)]:
        assert abs(1000*np.linalg.norm(r)/math.sqrt(len(T))-expected)<1e-7
    return dict(source=a,target=b,refit_lag=int(lag),lag_mass=float(ml),friction_mass=float(mf),
                damping=float(drag[q]),lag_rms_mm=lag_rms,friction_rms_mm=drag_rms,
                choice='delay' if lag_rms<=drag_rms else 'friction')


def main():
    check(read(OUT/'summary.json')['files'])
    for name in ('decision-check','gate-check','raw-check'):
        assert read(OUT/(name+'.json'))['passed']
    records=rows(OUT/'pairs.csv')
    # Selection reads only the frozen predicted category. No condition labels at this point.
    work=[(r['source'],r['target'],int(r['declared']),float(r['mass']),
           float(r['delay_mm']),float(r['friction_mm'])) for r in records if r['profile'] in ('delay','friction')]
    with ProcessPoolExecutor(max_workers=6) as pool:
        results=list(pool.map(refit,work,chunksize=8))
    by_target={r['target']:r for r in results}
    truth={r['id']:r for r in read(OUT/'plan.json')['runs']}
    data=[]
    for r in records:
        t=r['target']
        if t not in by_target:
            continue
        v=by_target[t]
        case=truth[t]
        data.append(dict(index=r['index'],stage=r['stage'],truth=r['truth'],old=r['profile'],
                   declared=r['declared'],actual=case['delay'],true_mass=case['mass'],
                   shared_mass=float(r['mass']),old_lag_mm=float(r['delay_mm']),
                   old_friction_mm=float(r['friction_mm']),**v))
    changed=[v for v in data if v['old']!=v['truth']]
    result=dict(exploratory=True,pairs_sha256=sha(OUT/'pairs.csv'),selected=len(data),
                old_errors=len(changed),new_errors=sum(v['choice']!=v['truth'] for v in data),
                fixed=sum(v['choice']==v['truth'] for v in changed),
                regressions=sum(v['old']==v['truth']!=v['choice'] for v in data),
                old_error_transitions=dict(Counter(str(r['declared'])+'->'+str(r['actual']) for r in changed)),
                refit_recovered_physical_lag=sum(r['refit_lag']==r['actual'] for r in changed),
                median_shared_abs_kg=median(abs(r['shared_mass']-r['true_mass']) for r in changed),
                median_refit_lag_abs_kg=median(abs(r['lag_mass']-r['true_mass']) for r in changed))
    save_csv(OUT/'refit-exploration.csv',data)
    write(OUT/'refit-exploration.json',result)
    print(result)


if __name__=='__main__':
    main()
