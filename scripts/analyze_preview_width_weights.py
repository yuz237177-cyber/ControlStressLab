"""Post-freeze diagnostic. Reweight the pulse hypotheses on fixed observed histories."""
import os
for var in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS'):
    os.environ[var]='1'

import csv
from pathlib import Path
from scipy.special import log_ndtr,logsumexp
from audit_preview_width_window import rows,read,physical,dlsim,np,sha

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'outputs/preview-repair-07'
OLD = ROOT/'outputs/preview-repair-06'


def fixed(archive,name,times):
    r = read(archive/'result.json')
    raw = rows(archive/'trace.csv')
    log = rows(archive/'observer.csv')
    assert sha(archive/'trace.csv')==r['trace_sha256']
    assert r['controller']['sampling']['measurement_delay_s']==.10
    assert r['controller']['no_pulse_prior']==.1
    model = physical(r['estimated_mass'],.02)
    u = [float(a['applied_input']) for a in raw[:-1]]
    y = dlsim(model,u,x0=[0.,0.])[1][:,0]
    step = dlsim(model,np.ones(len(u)),x0=[0.,0.])[1][:,0]
    onset = np.repeat(np.arange(60,391),91)
    width = np.tile(np.arange(30,121),331)
    off = onset + width
    # Each end sample affects position starting one interval later.
    for k in times:
        row = log[k]
        ti = np.arange(max(0,k-124),k-4)
        z = np.array([float(raw[j+5]['measurement']) for j in ti])-y[ti]
        age = ti[:,None]-np.arange(60,511)[None,:]
        h = np.where(age<0,0,step[np.maximum(age,0)])
        A = h[:,onset-60]-h[:,off-60]
        var = .005**2/float(row['likelihood_power_used'])
        gram = np.sum(A*A,axis=0)
        rhs = A.T@z
        den = gram+.25*var
        mu,sd = rhs/den,np.sqrt(var/den)
        low,high = (-2-mu)/sd,(2-mu)/sd
        p = np.where(low>0,log_ndtr(-low),log_ndtr(high))
        q = np.where(low>0,log_ndtr(-high),log_ndtr(low))
        mass = p+np.log(-np.expm1(np.minimum(q-p,0.)))
        lik = rhs**2/(2*var*den)-.5*np.log1p(4*gram/var)+mass-np.log1p(-2*np.exp(log_ndtr(-1.)))
        avg = np.clip(mu+sd/np.sqrt(2*np.pi)*(np.exp(-.5*low**2-mass)-np.exp(-.5*high**2-mass)),-2.,2.)
        for alpha in [4.,-2.,-5.]:
            tilt = alpha*(width-30)/90
            logw = lik+tilt+np.log(.9)-logsumexp(tilt)
            total = logsumexp(np.r_[np.log(.1),logw])
            w = np.exp(logw-total)
            hold = (onset<=k)&(off>k)
            force = np.sum(w[hold]*avg[hold])
            ended = np.sum(w[off<=k])
            seen = np.sum(w[off<k-5])
            error = abs(force-float(row['estimated_disturbance']))
            used = alpha==float(row['duration_log_odds_used'])
            if used:
                assert error<1e-7
            assert abs(ended+w[hold].sum()+w[onset>k].sum()+.1*np.exp(-total)-1)<1e-7
            yield dict(history=name,sample=k,time_s=k*.02,latest_measurement_s=(k-5)*.02,alpha=alpha,
                       used_on_this_history=used,force_N=force,ended_weight=ended,observable_end_weight=seen,
                       active_weight=w[hold].sum(),quiet_weight=.1*np.exp(-total),logged_force_N=float(row['estimated_disturbance']),
                       applied_N=u[k],fixed_history_trace=archive.relative_to(ROOT).as_posix()+'/trace.csv')


if __name__=='__main__':
    assert __debug__ and (OUT/'frozen/selection.json').exists()
    samples=[]
    for i in (0,1):
        for cid,archive in [(29,OLD/f'challenge/preview-c29-{60+i:03d}'),(34,OUT/f'diagnosis/preview-c34-{i:03d}')]:
            samples.extend(fixed(archive,f'C{cid}/#{268+i}',range(390,406)))
    for cid in (34,35,39):
        archive = OUT/f'screen/preview-c{cid}-007'
        indices = [int(v['sample_index']) for v in rows(archive/'observer.csv') if v['width_window_active']=='True']
        samples.extend(fixed(archive,f'C{cid}/#185',indices))
    with (OUT/'fixed-history-weights.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(samples[0]))
        w.writeheader()
        w.writerows(samples)
    print('records',len(samples))
    for v in samples:
        if v['history'].startswith('C34/') and v['sample'] in (395,400):
            print(v['history'],v['sample'],v['alpha'],*[round(float(v[x]),5) for x in ['ended_weight','observable_end_weight','force_N']])
