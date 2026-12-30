"""Pack inner products of the six independent prediction-error sequences for offline inspection."""
from pathlib import Path
import numpy as np
from lab_io import ROOT, OUT, rows, read, write, sha, NAMES

NOISE=ROOT/'outputs/log-replay-noise-02'
BATCHES=[f'repeat-{i}' for i in range(1,7)]


def products():
    report=read(NOISE/'independent-check.json')
    assert report['passed'] and report['records']==5760
    for name,h in report['files'].items():
        assert sha(NOISE/name)==h
    records={}
    for stage in BATCHES:
        assert sha(NOISE/stage/'independent-raw-audit.json')==report['batches'][stage]['sha256']
        for v in read(NOISE/stage/'results.json'):
            records[stage,v['case_index'],v['method']]=v
    src=rows(OUT/'fresh/pairs.csv')
    scores={(int(v['index']),v['route']):v for v in rows(NOISE/'scores.csv')}
    table={k:[] for k in sorted({v['route'] for v in src})}
    def signals(stage,i,method):
        r=records[stage,i,method]
        p=NOISE/r['trace_file']
        assert sha(p)==r['trace_sha256']
        return np.loadtxt(p,delimiter=',',skiprows=61,usecols=(3,5),max_rows=540)*[1000.,1.]
    for i in range(240):
        actual={m:np.array([signals(stage,i,m) for stage in BATCHES]) for m in NAMES}
        for record in [r for r in src if int(r['index'])==i]:
            name=record['target']
            with np.load(OUT/'fresh/predictions'/record['prediction'],allow_pickle=False) as f:
                pred=f[name][3,60:][:,[0,2]]*[1000.,1.]
            score=scores[i,record['route']]
            e=actual[name]-pred
            pair=[]
            for j,field in enumerate(('sensor','action')):
                mat=e[:,:,j]@e[:,:,j].T/540
                assert abs(float(score[field+'_corrected'])-mat[0,1])<1e-7
                pair.append(mat[np.triu_indices(6)].tolist())
            table[record['route']].append(pair)
    write(OUT/'repeat-products.json',table)
    print('6 directions, 240 cases each, 6 repeats and two quantities')


if __name__=='__main__':
    products()
