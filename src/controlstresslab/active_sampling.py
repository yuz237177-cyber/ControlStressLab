"""Transparent k-nearest-neighbour acquisition heuristics, not calibrated risk models."""
import math
import random

from .active_design import distance
from .tuning_protocol import THRESHOLDS


def margins(metrics, thresholds):
    """Positive = violation. Zero thresholds use a declared unit scale of one."""
    return {key: ((metrics[name]-limit)/(limit if limit>0 else 1.)
                  if metrics["status"]=="completed" and type(metrics.get(name)) in (int,float)
                  and math.isfinite(metrics[name]) else None)
            for key,name in THRESHOLDS.items() if (limit:=thresholds[key]) is not None}


def choose(pool, observations, method, c, seed):
    """Only previous observations enter this function; the pool has no outcomes."""
    seen={r["pool_index"] for r in observations}
    remaining=[i for i in range(len(pool)) if i not in seen]
    step=len(observations)
    if not remaining: raise ValueError("工况池已耗尽")
    if step<c["initial"]: return step,dict(reason="shared_initial",focus=None)
    def spread(i):
        return min(distance(pool[i]["unit_point"],r["unit_point"]) for r in observations)
    if method=="random":
        i=random.Random(f"random|{seed}|{step}").choice(remaining)
        return i,dict(reason="uniform_without_replacement",focus=None)
    if method=="space_filling" or method!="no_exploration" and (step-c["initial"])%c["exploration_every"]==0:
        i=max(remaining,key=lambda j:(spread(j),-j))
        return i,dict(reason="space_filling" if method=="space_filling" else "scheduled_global_exploration",focus=None,distance=spread(i))
    enabled=[key for key,x in c["thresholds"].items() if x is not None]
    def priority(key):
        values=[r["margins"][key] for r in observations if r["margins"][key] is not None]
        found=sum(x>0 for x in values)
        attempts=sum(r.get("decision",{}).get("focus")==key for r in observations)
        return (found>0,attempts+.5*found,-max(values,default=-1.),key)
    focus=None if method=="no_allocation" else min(enabled,key=priority)
    candidates=[]
    for i in remaining:
        neighbours=sorted(((distance(pool[i]["unit_point"],r["unit_point"]),r) for r in observations),key=lambda p:p[0])[:3]
        predicted={}
        for key in enabled:
            valid=[(d,r["margins"][key]) for d,r in neighbours if r["margins"][key] is not None]
            weights=[1/(d+.05) for d,_ in valid]
            predicted[key]=sum(w*max(-3.,min(3.,x)) for w,(_,x) in zip(weights,valid))/sum(weights) if valid else -1.
        d=spread(i)
        failures=[r for r in observations if r.get("signature")]
        near=min((distance(pool[i]["unit_point"],r["unit_point"]) for r in failures),default=1.)
        penalty=0. if method=="no_diversity" else .8*max(0.,1.-near/c["novelty_radius"])
        target=max(predicted.values()) if focus is None else predicted[focus]
        score=target+.35*d-penalty
        candidates.append((score,-i,i,dict(reason="neighbour_margin_acquisition",focus=focus,
            predicted_margins=predicted,exploration_distance=d,repeat_penalty=penalty,score=score,
            priority={k:list(priority(k)) for k in enabled})))
    _,_,i,decision=max(candidates,key=lambda row:row[:2])
    return i,decision


def signature(rows, record):
    """Descriptive buckets, not causal mechanisms or learned physical failure classes."""
    if not record["issues"]: return None
    mask=sorted({x["metric"] for x in record["issues"]})
    start=record["scenario"]["evaluation_start_s"]
    duration=record["scenario"]["duration_s"]
    valid=[r for r in rows if r["time_s"]>=start and r.get("output") is not None and r.get("reference") is not None]
    if not valid: return "|".join(mask)+"/no_trace"
    peak=max(valid,key=lambda r:abs(r["reference"]-r["output"]))
    bucket=lambda t:min(3,max(0,int(4*(t-start)/(duration-start))))
    sat=next((r["time_s"] for r in valid if r.get("applied_input") is not None and abs(r["applied_input"])>=record["input_limit"]*(1-1e-9)),None)
    sign="positive" if peak["reference"]-peak["output"]>=0 else "negative"
    return "|".join(mask)+f"/peak{bucket(peak['time_s'])}_{sign}/sat{bucket(sat) if sat is not None else 'none'}"


def summarize(records,c):
    groups=[];curves=[];archive=[]
    for seed in c["seeds"]:
        for method in c["methods"]:
            observed=sorted((r for r in records if r["subset"]=="search" and r["replicate_seed"]==seed and r["method"]==method),key=lambda r:r["step"])
            signatures={};violation_count=0;first=None;covered=set();worst={k:None for k,v in c["thresholds"].items() if v is not None}
            for n,r in enumerate(observed,1):
                # A numerical/plant failure is counted separately, not as a finite requirement violation.
                violated=[key for key,x in r["margins"].items() if x is not None and x>0]
                if violated:
                    violation_count+=1
                    if first is None:first=n
                    covered.update(violated)
                if r["signature"]:signatures.setdefault(r["signature"],[]).append(r)
                for key,x in r["margins"].items():
                    if x is not None:worst[key]=x if worst[key] is None else max(worst[key],x)
                curves.append(dict(seed=seed,method=method,evaluations=n,violating_runs=violation_count,
                    failure_types=len(signatures),constraints_found=len(covered),worst_margins=dict(worst)))
            failed=sum(r["metrics"]["status"]!="completed" for r in observed)
            invalid=sum(r["metrics"]["status"]=="completed" and any(v is None for v in r["margins"].values()) for r in observed)
            groups.append(dict(seed=seed,method=method,evaluations=len(observed),first_violation_at=first,
                violating_runs=violation_count,failure_types=len(signatures),constraints_found=sorted(covered),
                run_failures=failed,invalid_metrics=invalid,worst_margins=worst,
                simulator_seconds=sum(r["simulation_wall_s"] for r in observed),selection_seconds=sum(r["selection_wall_s"] for r in observed)))
            for label,group in signatures.items():
                representative=max(group,key=lambda r:max((x for x in r["margins"].values() if x is not None),default=-1.))
                archive.append(dict(seed=seed,method=method,signature=label,representative_case_id=representative["case_id"],
                    members=[r["case_id"] for r in group],representative_trace=representative["trace_file"]))
    holdout=[r for r in records if r["subset"]=="holdout"]
    return dict(groups=groups,curves=curves,archive=archive,
        holdout=dict(runs=len(holdout),not_met=sum(any(x["kind"]=="not_met" for x in r["issues"]) for r in holdout),
                     failed=sum(r["metrics"]["status"]!="completed" for r in holdout),
                     role="common independent input check of the fixed controller; never supplied to samplers; no tuning benefit claim"),
        scope="development_pilot; finite_pool_only; failure_types_are_descriptive_buckets; no_novelty_or_superiority_claim; search_failure_fraction_is_not_risk")
