"""Apply the declared post-freeze acceptance gates before providing a new preset."""
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from controlstresslab.experiment import atomic_json,sha,validate_config


def main():
    root=ROOT/"outputs/pid-papers-refinement-r2"
    read=lambda name:json.loads((root/name).read_text(encoding="utf8"))
    if (root/"promotion.json").exists():raise FileExistsError("保留验收决定")
    selection=read("search/selection.json");groups=read("validation/summary.json")["groups"]
    recovery=read("recovery/recovery-summary.json")["cases"];diagnostics=read("diagnostics/summary.json")["cases"]
    def worst(cid,family):return max(x["recovery_after_release_s"] for x in recovery if x["candidate_id"]==cid and ("pulse" in x["family"] if family=="pulse" else x["family"]=="initial_offset"))
    checks=dict(independent_raw_audit=read("independent-audit.json")["passed"],independent_models=read("independent-model-audit.json")["passed"],
        fresh_violation_count=sum(g["improved"]["unsuccessful"] for g in groups.values())<=sum(g["baseline"]["unsuccessful"] for g in groups.values()),
        fresh_mean_error=groups["fresh_domain"]["improved"]["mean"]["normalized_rmse"]<=groups["fresh_domain"]["baseline"]["mean"]["normalized_rmse"],
        fresh_sat_action_counts=all(sum(g["improved"]["violations"][m] for g in groups.values())<=sum(g["baseline"]["violations"][m] for g in groups.values()) for m in ("saturation_max","variation_max")),
        pulse_worst_recovery=worst(1,"pulse")<=worst(0,"pulse"),initial_worst_recovery=worst(1,"initial")<=worst(0,"initial"),
        recovery_tail=all(x["final_10s_max_abs_error"]<=.01 for x in recovery),persistent_load_and_stiffness_tail=all(x["final_10s_max_abs_error"]<=.01 for x in diagnostics if x["candidate_id"]==1))
    for stage in ("initial-screen","search","pulse-development","validation","recovery","diagnostics"):
        checks[stage+"_completed"]=read(stage+"/status.json")["artifacts_complete"] and all(x["metrics"]["status"]=="completed" for x in read(stage+"/results.json"))
        checks[stage+"_scipy"]=read({"initial-screen":"initial","pulse-development":"pulse"}.get(stage,stage)+"-scipy.json")["failed"]==0
    model=read("independent-model-audit.json")
    checks["twofold_decay"]=model["decay_ratio"]>=2.
    linear=read("linear-models.json")["entries"]
    checks["stationary_noise_proxy"]=max(x["noise"]["predicted_normalized_noise_variation_per_s"] for x in linear if x["role"]=="candidate")<=max(x["noise"]["predicted_normalized_noise_variation_per_s"] for x in linear if x["role"]=="baseline")+1e-10
    approved=all(checks.values())
    receipt=dict(approved=approved,checks=checks,selection_sha256=sha(root/"search/selection.json"),
                 protocol_sha256=sha(ROOT/"docs/PID_PAPERS_LONG_RECOVERY_PROTOCOL.md"),
                 scope="declared finite synthetic acceptance only; not zero failures or a global robustness theorem")
    atomic_json(root/"promotion.json",receipt)
    if not approved:print(json.dumps(receipt));return
    active=read("search/improved-active-config.json")
    validate_config(active["base"])
    for name,value in (("active-second-order-pid-papers.json",active),("experiment-second-order-pid-papers.json",active["base"])):
        destination=ROOT/"configs"/name
        if destination.exists():raise FileExistsError(destination)
        atomic_json(destination,value)
    print("APPROVED",json.dumps(receipt),flush=True)


if __name__=="__main__":main()
