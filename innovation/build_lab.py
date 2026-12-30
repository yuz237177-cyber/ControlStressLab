"""Pack a zero-network desktop and browser demonstrator from the sealed forecasts."""
import base64
import json
from pathlib import Path
from lab_io import ROOT, OUT, CORE, EXTRA, NAMES, require_frozen, read, rows, sha, check, params, write
import numpy as np
from controlstresslab.observer_compensation import observer_matrices

HERE=Path(__file__).parent
SAMPLES=[0,4,29,50,85,106,146,170,200,201,219,221,228,235]
ARCHIVE=[35,39,77,402,456,478,588,644]


def encode(mat):
    return base64.b64encode(np.ascontiguousarray(mat,dtype='<f8').tobytes()).decode('ascii')


def package(stage,ids):
    d=OUT/stage
    result={}
    names=NAMES if stage=='fresh' else (*NAMES,'C34')
    for i in ids:
        record={}
        for name in names:
            src=np.loadtxt(d/'signals'/f'{name}-{i:03}.csv',delimiter=',',skiprows=1)
            assert src.shape==(600,4)
            assert np.allclose(src[:,0],np.arange(600)/50)
            assert np.array_equal(src[:,1],np.r_[np.zeros(25),np.full(575,.5)])
            record[name]=encode(src[:,2:4].T)
        result[str(i)]=record
    return result


def condition_examples():
    home=ROOT/'outputs/log-compatibility-03'
    verify=read(home/'independent-check.json')
    assert verify['passed'] and verify['pairs']==960
    for k,h in verify['files'].items():
        assert sha(home/k)==h
    check(read(home/'signal-hashes.json'))
    table={}
    delay={}
    for v in rows(home/'pairs.csv'):
        i=v['index']
        if int(i) not in (1,3,41,95,125,175,203,219):
            continue
        rec=table.setdefault(i,{})
        for label,key in [('PID_aw','source'),(v['stage'],'target')]:
            mat=np.loadtxt(home/'signals'/v[key],delimiter=',',skiprows=1)
            assert mat.shape==(600,4)
            assert np.array_equal(mat[:,1],np.r_[np.zeros(25),np.full(575,.5)])
            rec[label]=encode(mat[:,2:4].T)
        delay[i]=int(v['delay'])
    assert len(table)==8 and all(len(keys)==5 for keys in table.values())
    return table,delay


def constants():
    conf=params()
    p=conf['PID_aw']
    a,b,g,*_=observer_matrices(p['nominal_mass'],p['nominal_damping'],p['nominal_stiffness'],p['dob_bandwidth'],.02,0)
    return dict(parameters=conf,observer=dict(ad=a.tolist(),bd=b.tolist(),gain=g.tolist()))


def make():
    require_frozen()
    for stage in ('fresh','development'):
        d=OUT/stage
        check(read(d/'scored.json')['files'])
        check(read(d/'signal-hashes.json'))
        audit=read(d/'independent-check.json')
        assert audit['passed'] and audit['scores_sha256']==sha(d/'scored.json')
    table={}
    delay={'fresh':{},'development':{}}
    for stage in delay:
        for record in read(OUT/stage/'jobs.json'):
            delay[stage][str(record['index'])]=record['delay']
    for v in rows(OUT/'fresh/pairs.csv'):
        table.setdefault(v['route'],[]).append([int(v['index']),float(v['fit_mm']),
           float(v['sensitivity_mm']),int(v['sensitivity_mm_rank']),int(v['mass_width_kg_rank']),
           int(v['change_N_rank']),int(v['oracle_rank'])])
    assert all(len(v)==240 and [x[0] for x in v]==list(range(240)) for v in table.values())
    data=dict(routes=[a+'__'+b for a,b in CORE],extra=[a+'__'+b for a,b in EXTRA],presets=constants(),
              delay=delay,table=table,development=package('development',ARCHIVE))
    data['compatibility'],delay['compatibility']=condition_examples()
    data['repeats']=read(OUT/'repeat-products.json')
    assert set(data['repeats'])==set(table)
    write(OUT/'ui-constants.json',data['presets'])
    html=(HERE/'lab_template.html').read_text(encoding='utf-8')
    for key,file in [('%%LOGIC%%','replay_core.js'),('%%UI%%','lab_ui.js'),('%%CSS%%','lab.css')]:
        html=html.replace(key,(HERE/file).read_text(encoding='utf-8'))
    for full,dest in ((False,ROOT/'examples/log-replay.html'),(True,OUT/'lab.html')):
        data.update(full=full,fresh=package('fresh',range(240) if full else SAMPLES))
        body=json.dumps(data,allow_nan=False,separators=(',',':'))
        assert '</script' not in body and html.count('%%DATA%%')==1
        dest.write_text(html.replace('%%DATA%%',body),encoding='utf-8')
        print(dest.name,dest.stat().st_size,flush=True)


if __name__=='__main__':
    make()
