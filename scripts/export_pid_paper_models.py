"""Save portable full-state linear models, reference response and noise audit inputs."""
import json
from copy import deepcopy
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
sys.path.insert(0,str(ROOT/"skills/control-stability-research/scripts"))
from pid_noise_audit import audit
from controlstresslab.frequency_model import compile_model,response
from controlstresslab.experiment import sha


def main(root):
    output=root/"linear-models.json"
    if output.exists():raise FileExistsError(output)
    selection=json.loads((root/"search/selection.json").read_text(encoding="utf8"))
    base=selection["active"]["base"];entries=[]
    frequencies=[.2,.5,1.,2.,5.,10.,40.,120.]
    for role,params in (("baseline",selection["baseline"]["parameters"]),("candidate",selection["candidate"]["parameters"])):
        for mass in (.5,.825,1.15,1.475,1.8):
            for delay in range(16):
                c=deepcopy(base);c["plant"]["mass_kg"]=mass;c["conditions"]["measurement_delay_s"]=delay*.02;c["controllers"][1]["parameters"]=params
                model=compile_model(c,"PID_aw");values=response(model,frequencies)
                entries.append(dict(role=role,mass_kg=mass,delay_s=delay*.02,model=model,noise=audit(model,.005,5.),
                    frequency={key:[dict(real=float(z.real),imag=float(z.imag)) for z in value] for key,value in values.items()}))
    result=dict(selection_sha256=sha(root/"search/selection.json"),omega_rad_s=frequencies,entries=entries)
    output.write_text(json.dumps(result,indent=2,allow_nan=False),encoding="utf8")
    print("Saved",len(entries),"complete model audit inputs")


if __name__=="__main__":main(Path(sys.argv[1]))
