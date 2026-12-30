"""Repository-relative I/O and immutable manifests for the replay pilot."""
import csv
import hashlib
import json
import os
from pathlib import Path
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'outputs/log-replay-01'
OLD = ROOT/'outputs/preview-breadth-09'
CONFIG = ROOT/'configs/experiment-second-order-nominal.json'
PROTOCOL = ROOT/'docs/LOG_REPLAY_01_PROTOCOL.md'
sys.path.insert(0, str(ROOT/'src'))
for key in ('MKL_NUM_THREADS','OMP_NUM_THREADS','OPENBLAS_NUM_THREADS'):
    os.environ[key] = '1'

NAMES = ('PI','PID_aw','TwoDOF_PID','LADRC')
CORE = [(a,b) for a in NAMES for b in NAMES if a != b and 'PID_aw' in (a,b)]
EXTRA = [('C34',b) for b in NAMES]


def now():
    return datetime.now(timezone.utc).isoformat()


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def write(path, data, immutable=False):
    if immutable and path.exists():
        if read(path) != data:
            raise ValueError(f'Registered file differs: {path}')
        return
    path.parent.mkdir(parents=True,exist_ok=True)
    temp = path.with_suffix(path.suffix+'.tmp')
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False)+'\n',encoding='utf-8')
    temp.replace(path)


def rows(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def save_csv(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(data[0]))
        writer.writeheader()
        writer.writerows(data)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest(paths):
    return {p.relative_to(ROOT).as_posix():sha(p) for p in sorted(set(paths))}


def check(hashes):
    for k,h in hashes.items():
        if sha(ROOT/k)!=h:
            raise ValueError(f'File changed: {k}')


def params():
    presets = read(CONFIG)['controllers']
    assert [v['name'] for v in presets]==list(NAMES)
    return {v['name']:v['parameters'] for v in presets}


def require_frozen():
    lock=read(OUT/'frozen/method.json')
    check(lock['files'])
    return sha(OUT/'frozen/method.json')
