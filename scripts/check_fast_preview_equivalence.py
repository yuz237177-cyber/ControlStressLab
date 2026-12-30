"""Software equivalence checks; these executions are not performance evidence."""
from copy import deepcopy
import csv, json, sys, time
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from preview_fast_pulse_mpc import PreviewFastPulseMPC,prefix_dictionary
from preview_pulse_mpc import PreviewPulseMPC
from controlstresslab.experiment import scenario_for,plant_for_config,atomic_json,sha
from controlstresslab.simulation import simulate
from controlstresslab.cli import write_csv
from controlstresslab.coverage import COLUMN_MAP
from controlstresslab.tuning_protocol import input_payload
OUT=ROOT/'outputs/preview-fast-equivalence-2026-11-03'

def main():
    if (OUT/'receipt.json').exists():raise FileExistsError(OUT)
    OUT.mkdir(exist_ok=True);base=json.loads((ROOT/'configs/experiment-second-order-nominal.json').read_text(encoding='utf-8'))
    specs=((.5,.1,2.,1.2,.6),(1.8,.1,-2.,1.2,2.4),(1.13,.04,-1.4,7.52,1.14),(1.15,.1,0.,1.2,.6))
    records=[]
    for i,(mass,delay,amplitude,start,width) in enumerate(specs):
        c=deepcopy(base);c['plant']['mass_kg']=mass;c['conditions'].update(measurement_delay_s=delay,seed=226001+i)
        c['disturbance'].update(amplitude=amplitude,start_s=start,pulse_width_s=width)
        outputs=[]
        for label,cls in (('original',PreviewPulseMPC),('prefix',PreviewFastPulseMPC)):
            folder=OUT/(f'{i}-{label}'+('-grid' if i==2 else ''));elapsed=None
            if folder.exists():
                assert json.loads((folder/'config.json').read_text(encoding='utf-8'))==c
                assert all((folder/n).is_file() for n in ('trace.csv','observer.csv','pulse-fit.csv','input.json'))
                assert json.loads((folder/'input.json').read_text(encoding='utf-8'))==json.loads(json.dumps(input_payload(c)))
            else:
                folder.mkdir();s=scenario_for(c)
                ctl=cls([s.reference.at(k*s.dt_s) for k in range(601)],ridge=.25,move_weight=1e-5,solver='bvls',solver_iterations=200)
                before=time.perf_counter();r=simulate(plant_for_config(c),ctl,s);elapsed=time.perf_counter()-before
                assert r.status=='completed',r.reason
                atomic_json(folder/'config.json',c);atomic_json(folder/'input.json',input_payload(c))
                write_csv(folder/'trace.csv',[{a:row[b] for a,b in COLUMN_MAP.items()} for row in r.rows])
                write_csv(folder/'observer.csv',ctl._observer_log);write_csv(folder/'pulse-fit.csv',ctl.pulse_log)
            with (folder/'trace.csv').open(encoding='utf-8') as f:raw=list(csv.DictReader(f))
            with (folder/'pulse-fit.csv').open(encoding='utf-8') as f:fit=list(csv.DictReader(f))
            assert len(raw)==601 and len(fit)==600
            outputs.append((raw,fit,elapsed));print(i,label,elapsed,flush=True)
        first,second=outputs
        maximum_u=max(abs(float(a['requested_input'])-float(b['requested_input'])) for a,b in zip(first[0][:-1],second[0][:-1]))
        maximum_y=max(abs(float(a['output'])-float(b['output'])) for a,b in zip(first[0],second[0]))
        maximum_amp=max(abs(float(a['estimated_amplitude'])-float(b['estimated_amplitude'])) for a,b in zip(first[1],second[1]))
        decisions=all(a['estimated_onset_s']==b['estimated_onset_s'] and a['estimated_end_s']==b['estimated_end_s'] for a,b in zip(first[1],second[1]))
        assert max(maximum_u,maximum_y,maximum_amp)<=1e-7 and decisions,(i,maximum_u,maximum_y,maximum_amp,decisions)
        records.append(dict(case=i,max_input_difference=maximum_u,max_output_difference=maximum_y,max_amplitude_difference=maximum_amp,
            decisions_identical=decisions,old_seconds=first[2],new_seconds=second[2]))
    largest=0.
    for index in (0,26,52):
        states,events,design,norm,cross,starts,ends=prefix_dictionary(index,.02,602)
        for sample in (90,175,355,599):
            for pair in (0,len(starts)//2,len(starts)-1):
                a,b=starts[pair],ends[pair];age=sample-events[b]
                actual=float(design[:sample+1,a]@design[:sample+1,b])
                fast=0. if age<0 else cross[events[b]-events[a],age]
                largest=max(largest,abs(actual-fast));assert abs(actual-fast)<1e-10
    sources={name:sha(Path(__file__).with_name(name)) for name in ('preview_bank_mpc.py','preview_pulse_mpc.py','preview_fast_pulse_mpc.py','check_fast_preview_equivalence.py')}
    for name in sources:(OUT/name).write_bytes(Path(__file__).with_name(name).read_bytes())
    atomic_json(OUT/'receipt.json',dict(passed=True,feedback_executions=8,performance_budget_executions=0,
        cases=records,max_cross_product_difference=largest,source_sha256=sources,scope='Arithmetic equivalence software checks, not new performance validation'))
    print(json.dumps(records),flush=True)
if __name__=='__main__':main()
