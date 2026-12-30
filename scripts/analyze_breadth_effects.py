"""Fixed contrasts and a post-hoc accounting of the effect of different executed actions."""
from collections import defaultdict
from itertools import product
from statistics import fmean

import numpy as np

from measure_preview_breadth import OUT, PHASES, PREVIEW, metrics, rows, table

ARMS = (34, 41, 44, 45, 46, 47, 50, 51)
EFFECTS = ('reserve', 'boost', 'boost:reserve', 'prior', 'prior:reserve', 'prior:boost', 'prior:boost:reserve')
PERIODS = ('before', 'blind', 'early', 'remaining', 'after')


def factor():
    data = metrics('factor')
    ids = {v['input_sha256'] for v in data}
    noise = [r for r in metrics('noise') if r['input_sha256'] in ids]
    experiments = defaultdict(dict)
    for r in data+noise:
        experiments[r['index']][int(r['method'][1:])] = r
    assert len(experiments) == len(ids) == 24
    effects, cells = [], []
    for i, arms in sorted(experiments.items()):
        assert set(arms) == set(ARMS) | {14546}
        assert len({a['estimate'] for a in arms.values()}) == len({a['input_sha256'] for a in arms.values()}) == 1
        c = arms[34]
        side = 'L' if c['estimate'] <= .8 else 'H' if c['estimate'] >= 1.5 else 'M'
        matched = {'L':45, 'H':46, 'M':34}[side]
        assert arms[matched]['trace_sha256'] == arms[14546]['trace_sha256']
        core = dict(index=i, input_sha256=c['input_sha256'], side=side, mass=c['mass'], seed=c['seed'],
                    amplitude=c['amplitude'], equivalent_arm=matched)
        cells.append(dict(core, **{'C'+str(cid)+'_nrmse':r['nrmse'] for cid,r in sorted(arms.items())}))
        for mask, name in enumerate(EFFECTS, 1):
            # Coded +/-1 means. Each column is positive-level mean minus negative-level mean.
            def contrast(key):
                return sum(r[key] * np.prod([1 if code&bit else -1 for bit in (1,2,4) if mask&bit])
                           for code,r in enumerate(arms[cid] for cid in ARMS))/4
            effects.append(dict(core, effect=name, nrmse_pp=100*contrast('nrmse'),
                                action_per_s=contrast('action'), load_mm2s=contrast('load_mm2s'),
                                post_mm2s=contrast('post_mm2s')))
    table(OUT/'factor-cells.csv',cells)
    table(OUT/'factor-contrasts.csv',effects)
    summary = []
    for side,amp in product(('L','H'),(-2.,-.55,0.,2.)):
        for name in EFFECTS:
            g = [v for v in effects if (v['side'],v['amplitude'],v['effect']) == (side,amp,name)]
            assert g
            summary.append(dict(side=side, amplitude=amp, effect=name, pairs=len(g),
                           mean_pp=fmean(v['nrmse_pp'] for v in g), mean_action=fmean(v['action_per_s'] for v in g),
                           min_pp=min(v['nrmse_pp'] for v in g),max_pp=max(v['nrmse_pp'] for v in g)))
    table(OUT/'factor-by-group.csv',summary)
    for cid in ARMS:
        g = [arms[cid] for arms in experiments.values()]
        print('C'+str(cid),sum(v['passed'] for v in g),max(v['nrmse'] for v in g))
    return cells


def impulse(mass, n):
    # Analytic exact zero-order-hold displacement for one 20 ms interval at +1 N.
    t = np.arange(n+1)/50.
    a = .3/mass
    b = np.sqrt(4/mass - a*a)
    step = 250*(1-np.exp(-a*t)*(np.cos(b*t)+a*np.sin(b*t)/b))
    return np.r_[0.,np.diff(step)]


def calculate(a,b,full=False):
    assert a['input_sha256'] == b['input_sha256']
    assert a['method']=='C34' and b['method']=='C14546'
    n = 600
    start = round(50*a['start'])
    first = start+round(50*a['delay'])+1
    end = start+round(50*a['width'])
    # Periods refer to when an action is taken, not when its consequences are seen.
    cuts = (0,start,first,start+15,end,n)
    base = dict(index=a['index'], family=a['family'], mass=a['mass'], delay=a['delay'],
                estimate=a['estimate'], amplitude=a['amplitude'], start=a['start'],width=a['width'],
                seed=a['seed'], input_sha256=a['input_sha256'], delta_pp=100*(b['nrmse']-a['nrmse']))
    if a['trace_sha256'] == b['trace_sha256'] and not full:
        return dict(base,total_mm2s=0.,max_error_mm=0.,**{k+'_mm2s':0. for k in PERIODS})
    paths = [OUT/v['trace'] for v in (a,b)]
    records = [rows(p) for p in paths]
    y, u = [np.array([[float(x[key]) for x in trace[:n]] for trace in records]) for key in ('output','applied_input')]
    e = (y-np.r_[np.zeros(25),np.full(n-25,.5)])*1000.
    h = impulse(a['mass'],n)
    du = u[1]-u[0]
    err = float(np.max(np.abs(np.convolve(du,h)[:n]-(e[1]-e[0]))))
    assert err < 1e-7
    weight = e.sum(axis=0)/50.
    weight[:25] = 0.
    # <w,H du> = <H^T w,du>, with H the sampled response to an applied force.
    dc = du*np.convolve(weight[::-1],h)[:n][::-1]
    value = float(dc.sum())
    assert abs(value-11.5*500**2*(b['nrmse']**2-a['nrmse']**2))<1e-6
    parts = {k+'_mm2s':float(dc[left:right].sum()) for k,left,right in zip(PERIODS,cuts,cuts[1:])}
    assert abs(value-sum(parts.values()))<1e-8
    if full:
        log = [rows(p.with_name('observer.csv')) for p in paths]
        def val(j,k,name):
            return float(log[j][k][name])
        output = []
        for k in range(n):
            period = next(name for name,left,right in zip(PERIODS,cuts,cuts[1:]) if left<=k<right)
            v = dict(time_s=k/50, interval=period, disturbance=float(records[0][k]['disturbance']),
                     e34_mm=e[0,k],e14546_mm=e[1,k],u34_N=u[0,k],u14546_N=u[1,k],
                     measurement34=float(records[0][k]['measurement']),measurement14546=float(records[1][k]['measurement']),
                     est34_N=val(0,k,'estimated_disturbance'),est14546_N=val(1,k,'estimated_disturbance'),
                     prior=val(1,k,'guard_prior'),residual_mm=1000*val(1,k,'guard_residual'),
                     boost_mm=1000*val(1,k,'guard_boost'),enabled=log[1][k]['guard_enabled'],
                     delta_cost_at_output_mm2s=(e[1,k]-e[0,k])*weight[k],
                     delta_cost_by_action_mm2s=dc[k])
            output.append(v)
        folder = OUT/'failure-details'
        folder.mkdir(exist_ok=True)
        table(folder/f"{a['index']:03d}.csv", output)
    return dict(base,total_mm2s=value,max_error_mm=err,**parts)


def contributions(short):
    paired = defaultdict(dict)
    for v in short:
        if v['method'] in PREVIEW:
            paired[v['input_sha256']][v['method']] = v
    data = []
    for group in paired.values():
        a,b = [group[k] for k in PREVIEW]
        data.append(calculate(a,b,not a['passed'] or not b['passed']))
    data.sort(key=lambda r:r['index'])
    table(OUT/'action-attribution.csv',data)
    print(len(data),'reconstructions, worst discrepancy (mm)',max(v['max_error_mm'] for v in data),flush=True)
    return data


if __name__ == '__main__':
    factor()
    for r in contributions([v for stage in PHASES for v in metrics(stage)]):
        if r['index'] in (588,638,644):
            print(r['index'],[round(r[k+'_mm2s'],2) for k in PERIODS])
