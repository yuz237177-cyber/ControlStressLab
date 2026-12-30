"""Build common no-event target paths from a declared scenario relaxation."""
import itertools,json,sys
from pathlib import Path
import numpy as np
from scipy.signal import cont2discrete
import check_causal_envelope as lp
ROOT=lp.ROOT;OUT=ROOT/'outputs/preview-reserve-policy-2026-11-03'
def main():
    mass=float(sys.argv[1]);folder=OUT/f'mass-{mass}'
    if not OUT.exists():OUT.mkdir()
    scenarios=[dict(start=s,amplitude=d,width=w) for s,d,w in itertools.product((1.2,7.8),(-2.,2.),(.6,2.4))]+[dict(start=12.,amplitude=0.,width=0.,no_pulse=True)]
    receipt=lp.solve(folder,[s['start'] for s in scenarios],mass=mass,scenarios=scenarios,with_tv=True)
    (folder/'protocol.md').write_bytes((ROOT/'docs/PREVIEW_RESERVE_POLICY_PROTOCOL.md').read_bytes());(folder/'runner-source.py').write_bytes(Path(__file__).read_bytes());(folder/'common-lp-source.py').write_bytes(Path(lp.__file__).read_bytes())
    if not receipt['success']:return
    plan=json.loads((folder/'plan.json').read_text(encoding='utf-8'));solution=np.load(folder/'solution.npz')['x'];base=plan['states'][-1]
    target=solution[base+2*np.arange(601)].tolist()
    (folder/'reference-target.json').write_text(json.dumps(dict(nominal_mass=mass,values=target,external_reference_unchanged=True,internal_trajectory_only=True),indent=2),encoding='utf-8')
if __name__=='__main__':main()
