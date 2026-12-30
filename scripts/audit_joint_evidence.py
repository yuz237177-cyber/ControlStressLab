"""Audit a completed development stage early, then verify all immutable evidence."""
import hashlib,json,sys
from pathlib import Path
from check_compensation_evidence import audit_stage,audit_models
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main(root,development_only=False):
    cache=root/'development-audit.json';base=Path(__file__).with_name('check_compensation_evidence.py')
    if development_only:
        if cache.exists():raise FileExistsError(cache)
        result=audit_stage(root/'development')
        cache.write_text(json.dumps(dict(result=result,checksums_sha256=sha(root/'development/checksums.json'),oracle_script_sha256=sha(base)),indent=2),encoding='utf-8')
        print(json.dumps(result));return
    output=root/'independent-audit.json'
    if output.exists():raise FileExistsError(output)
    stages={}
    for folder in root.iterdir():
        if not folder.is_dir() or not (folder/'manifest.json').exists():continue
        if folder.name=='development' and cache.exists():
            saved=read(cache);assert saved['oracle_script_sha256']==sha(base) and saved['checksums_sha256']==sha(folder/'checksums.json')
            for name,h in read(folder/'checksums.json').items():assert sha(folder/name)==h,name
            stages[folder.name]=saved['result']
        else:stages[folder.name]=audit_stage(folder)
    result=dict(passed=True,stages=stages,total_runs=sum(v['records'] for v in stages.values()),models=audit_models(root),
                scope='Independent recorded-input controller/observer recursion, physical replay, metrics and full matrices; cached development reuses exact replay only after all member hashes and oracle script are reverified')
    output.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))
if __name__=='__main__':main(Path(sys.argv[1]),sys.argv[2:]==['development'])
