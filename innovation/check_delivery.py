"""Read-only verification of archived input, forecast, simulation, scoring and demo chains."""
from concurrent.futures import ThreadPoolExecutor
import argparse
from itertools import combinations
import json
import math
from pathlib import Path
import re
from zipfile import ZipFile
from lab_io import ROOT,OUT,OLD,require_frozen,read,check,rows,sha,manifest,write

HERE=Path(__file__).parent
NOISE=ROOT/'outputs/log-replay-noise-02'
PAIR=ROOT/'outputs/log-compatibility-03'
RECEIPT=OUT/'delivery-checks.json'
STAGES=('source','match','shift02','shift10','shift50')
REPEATS=tuple('repeat-'+str(k) for k in range(1,7))


def verify_hashes(all_files):
    def compare(task):
        path,want=task
        if sha(path)!=want:
            raise ValueError('File changed: '+str(path))
    with ThreadPoolExecutor(max_workers=8) as pool:
        for _ in pool.map(compare,all_files.items()):
            pass


def check_repeats():
    products=read(OUT/'repeat-products.json')
    keys=list(combinations(range(2,6),2))
    pairs=[(i,j) for i in range(6) for j in range(i,6)]
    assert len(products)==6 and all(len(x)==240 for x in products.values())
    count=0
    for rec in rows(NOISE/'scores.csv'):
        for x,field in zip(products[rec['route']][int(rec['index'])],('sensor','action'),strict=True):
            assert len(x)==21 and all(map(math.isfinite,x))
            g=dict(zip(pairs,x))
            raw=(g[0,0]+g[1,1])/2
            calc=(raw,raw-g[0,1],g[0,1],math.fsum(g[k] for k in keys)/6)
            for s,val in zip(('raw','noise','corrected','reference'),calc):
                assert abs(float(rec[field+'_'+s])-val)<1e-7
            for i,j in combinations(range(6),2):
                assert 2*g[i,j]<=g[i,i]+g[j,j]+1e-8
            count+=1
    assert count==2880
    return count


def check_display():
    htmls=[ROOT/'examples/log-replay.html',OUT/'lab.html']
    ui=read(OUT/'browser-check.json')
    assert ui['passed'] and not ui['errors'] and not ui['network']
    assert ui['test_pairs']==1472 and ui['compatibility_pairs']==960 and ui['editions']==2
    repeats=read(OUT/'repeat-products.json')
    for dest,n in zip(htmls,(14,240)):
        body=dest.read_text(encoding='utf-8')
        d=json.loads(body.split('<script type="application/json" id="data">')[1].split('</script>')[0])
        assert len(d['fresh'])==n and len(d['compatibility'])==len(d['development'])==8
        assert d['repeats']==repeats and d['presets']==read(OUT/'ui-constants.json')
        assert len(d['table'])==6 and all(len(v)==240 for v in d['table'].values())
        assert '%%' not in body and 'script src=' not in body and 'default-src' in body
        for file in ('lab.css','replay_core.js','lab_ui.js'):
            assert (HERE/file).read_text(encoding='utf-8') in body
    with ZipFile(OUT/'ControlStressLab-demo.zip') as archive:
        assert archive.testzip() is None and len(archive.namelist())==23
        assert archive.read('log-replay.html')==htmls[0].read_bytes()
        assert archive.read('logs/replay-221/target.csv')==(OUT/'fresh/signals/PI-221.csv').read_bytes()
        for name in archive.namelist():
            if name.startswith('figures/'):
                assert archive.read(name)==(ROOT/'docs/design'/Path(name).name).read_bytes()
    count=0
    for path in [ROOT/'docs/LOG_REPLAY_RESULTS.md',HERE/'README.md']:
        for dest in re.findall(r'\]\(([^)]+)\)',path.read_text(encoding='utf-8')):
            if dest.startswith('https://') or dest.endswith('delivery-checks.json'):
                continue
            assert (path.parent/dest).is_file(),dest
            count+=1
    return count


def validate():
    frozen=require_frozen()
    for folder in (OLD,ROOT/'outputs/preview-response-10'):
        receipt=read(folder/'delivery-checks.json')
        assert receipt['checks_passed']
        check(receipt['files'])
    hashes={}
    evidence=set()
    def add(base,items):
        for key,value in items.items():
            p=base/key
            assert hashes.setdefault(p,value)==value
    def keep(folder):
        evidence.update(p for p in folder.iterdir() if p.is_file() and p!=RECEIPT)
    for home in (OUT,NOISE,PAIR,HERE,OUT/'frozen'):
        keep(home)
    for home in (OUT,NOISE,PAIR):
        add(ROOT,read(home/'registration.json')['files'])
    files=[ROOT/'Start-Log-Replay.cmd',ROOT/'examples/log-replay.html']
    files.extend((ROOT/'docs').glob('LOG_REPLAY*.md'))
    figures=list((ROOT/'docs/design').glob('log-replay-01-*.*'))
    assert len(figures)==10
    for p in figures:
        assert p.stat().st_size>10000
        if p.suffix=='.png':
            assert p.read_bytes().startswith(b'\x89PNG')
        else:
            assert p.suffix=='.svg' and '<svg' in p.read_text(encoding='utf-8')
    evidence.update(files+figures)
    lock=read(OUT/'frozen/method.json')
    assert lock['frozen_utc']>read(OUT/'registration.json')['created']
    assert read(OUT/'development/development-check.json')['tests']==11
    for stage,n in [('development',6700),('fresh',1440)]:
        folder=OUT/stage
        keep(folder)
        add(ROOT,read(folder/'signal-hashes.json'))
        add(ROOT,read(folder/'scored.json')['files'])
        sealed=read(folder/'predictions.json')
        tested=read(folder/'independent-check.json')
        assert sealed['signal_index_sha256']==sha(folder/'signal-hashes.json')
        assert tested['passed'] and tested['pairs']==n==sealed['pairs']
        assert tested['source_sha256']==sha(HERE/'independent.py')
        assert tested['scores_sha256']==sha(folder/'scored.json')
        assert len(sealed['records'])==tested['source_logs']
        add(folder/'predictions',{r['file']:r['sha256'] for r in sealed['records']})
        add(ROOT,{r['path']:r['trace_sha256'] for r in rows(folder/'truth-index.csv')})
        pairs={(r['index'],r['route']):r for r in rows(folder/'pairs.csv')}
        diagnosis=rows(folder/'diagnosis.csv')
        assert len(pairs)==len(diagnosis)==n
        for r in diagnosis:
            row=pairs[r['index'],r['route']]
            assert row['input_sha256']==r['input_sha256']
            assert abs(float(r['total_mm'])-float(row['fit_mm']))<1e-7
            assert float(r['max_identity_error_m'])<1e-8
        if stage=='fresh':
            assert sealed['frozen_sha256']==frozen==read(folder/'plan.json')['frozen_sha256']
            assert lock['frozen_utc']<sealed['sealed']<read(NOISE/'registration.json')['created']
            assert len(rows(folder/'worse-than-nominal.csv'))==5
            hard=[v for v in pairs.values() if int(v['oracle_rank'])<=24]
            assert len(hard)==144 and sum(int(v['sensitivity_mm_rank'])<=48 for v in hard)==106
    prior=set(read(OLD/'observed-after-development.json'))
    assert len(prior)==5950
    simulations=0
    for home,stages,fname,num in [(OUT,('fresh',),'observed-after-replay.json',6190),
                                  (NOISE,REPEATS,'observed-after-repeats.json',7630),
                                  (PAIR,STAGES,'observed-after-compatibility.json',8830)]:
        if home!=OUT:
            audit=read(home/'independent-check.json')
            assert audit['passed'] and audit['records']==(1200 if home==PAIR else 5760)
            assert read(home/'registration.json')['first_lock']==frozen
            add(home,audit['files'])
        for stage in stages:
            folder=home/stage
            keep(folder)
            keys=read(folder/'plan.json')['input_sha256']
            assert len(set(keys))==len(keys)==240 and not prior.intersection(keys)
            prior.update(keys)
            path=folder/'independent-raw-audit.json'
            witness=(read(folder/'independent-check.json')['fresh_simulation']['raw_sha256']
                     if home==OUT else audit['batches'][stage]['sha256'])
            assert sha(path)==witness
            raw=read(path)
            assert raw['passed'] and raw['records']==(240 if home==PAIR else 960)
            add(home,raw['files_sha256'])
            simulations+=raw['records']
        assert prior==set(read(home/fname)) and len(prior)==num
    assert simulations==7920
    assert read(PAIR/'independent-check.json')['driver_sha256']==sha(HERE/'compat_recheck.py')
    add(ROOT,read(PAIR/'signal-hashes.json'))
    assert [int(r['conflict']) for r in rows(PAIR/'groups.csv')]==[1,204,240,240]
    assert read(PAIR/'summary.json')['decisions']==sha(PAIR/'decisions.json')
    assert len(read(PAIR/'summary.json')['errors'])==37
    assert read(NOISE/'summary.json')['directions_closer']==6
    repeat_count=check_repeats()
    links=check_display()
    print('Checking registered trajectories, predictions and dependencies',len(hashes),flush=True)
    verify_hashes(hashes)
    return dict(checks_passed=True,scope='Simulated prediction, review and paired-log consistency only',
                replay_freeze=frozen,verified_files=len(hashes),prior_receipts=['09','10'],
                simulations=simulations,development_pairs=6700,fresh_pairs=1440,
                noise_grams=repeat_count,compatibility_pairs=960,observed_fingerprints=len(prior),
                tests=11,local_links=links,figures_png_svg=5,browser=read(OUT/'browser-check.json'),
                files=manifest(evidence))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--verify',action='store_true')
    args=parser.parse_args()
    if not __debug__:
        raise RuntimeError('Assertions required')
    if args.verify:
        assert RECEIPT.is_file()
        check(read(RECEIPT)['files'])
    result=validate()
    if args.verify:
        assert result==read(RECEIPT)
    else:
        write(RECEIPT,result)
    print('Passed',len(result['files']),'artifacts,',result['simulations'],'new simulations',sha(RECEIPT))
