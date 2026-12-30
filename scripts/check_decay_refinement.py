"""Independent physical-coordinate pole, ranking and per-point Lyapunov replay.

No product imports. Compatible with the separate Python 3.9 / SciPy environment.
Each delay has its own coordinates and P; no common/switching certificate claimed.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import platform
import numpy as np
import scipy
from scipy.linalg import solve_discrete_lyapunov
from check_refinement_poles import internal
from check_tuning_evidence import check_pid


def physical_matrix(mass, delay, parameters, dt, physical):
    if parameters["ki"]:
        return internal(mass, delay, parameters, dt, physical)
    from scipy.signal import cont2discrete
    a = [[0., 1.], [-physical["stiffness_N_m"]/mass, -physical["damping_N_s_m"]/mass]]
    system = tuple(np.asarray(x, dtype=float) for x in (a, [[0.], [1./mass]], [[1., 0.]], [[0.]]))
    ad, bd, _, _, _ = cont2discrete(system, dt)
    alpha = math.exp(-dt/parameters["derivative_filter_s"])
    n = 4+delay
    def step(state):
        y = state[4] if delay else state[0]
        derivative = alpha*state[3]+(1-alpha)*(y-state[2])/dt
        u = -parameters["kp"]*y-parameters["kd"]*derivative
        following = list(ad@state[:2]+bd[:, 0]*u)+[y, derivative]
        if delay: following += list(state[5:])+[state[0]]
        return following
    return np.column_stack([step(v) for v in np.eye(n)])


def main(root, output):
    if output.exists(): raise FileExistsError(output)
    read = lambda p: json.loads(p.read_text(encoding="utf8"))
    s = read(root/"search/selection.json")
    plan = read(root/"search/plan.json")
    screen = read(root/"search/stability-screen.json")
    base = s["active"]["base"]
    count, max_difference = 0, 0.
    rates = {}
    for entry in screen["candidates"]:
        if not entry["passed"]: continue
        worst = math.inf
        for point in entry["points"]:
            a = physical_matrix(point["mass"], round(point["delay_s"]/.02), entry["parameters"], .02, base["plant"])
            rho = float(max(abs(np.linalg.eigvals(a))))
            assert rho < 1.-1e-8
            max_difference = max(max_difference, abs(rho-point["spectral_radius"]))
            assert abs(rho-point["spectral_radius"]) < 1e-9
            worst = min(worst, -math.log(rho)/.02)
            count += 1
        rates[entry["candidate_id"]] = worst
    assert count == plan["config"]["global_candidates"]*80
    baseline_rate = rates[0]
    assert math.isclose(baseline_rate, s["decay_policy"]["baseline_rate_per_s"], abs_tol=1e-9)
    if "nyquist_gain_cap" in s["decay_policy"]:
        cap = s["decay_policy"]["nyquist_gain_cap"]
        for entry in screen["candidates"]:
            p = entry["parameters"]
            gain = p["kp"]+p["ki"]*.01+2*p["kd"]*math.tanh(.01/p["derivative_filter_s"])/.02
            assert math.isclose(gain, entry["nyquist_gain"], abs_tol=1e-12)
            if entry["passed"]: assert gain <= cap
    records = read(root/"search/results.json")
    assessed = read(root/"search/summary.json")["candidates"]
    def violations(cid, metric):
        return sum(any(x["metric"] == metric for x in r["issues"]) for r in records if r["candidate_id"] == cid)
    if s["decay_policy"].get("comparison_only"):
        qualified = [x for x in assessed[1:] if rates[x["candidate_id"]] >= 4*baseline_rate and x["score"][0] == 0 and
                     x["score"][4] <= assessed[0]["score"][4] and x["score"][5] <= assessed[0]["score"][5] and all(
                         violations(x["candidate_id"], m) <= violations(0, m) for m in ("saturation_fraction", "input_variation_rate"))]
        assert set(s["comparison_pool_ids"]) == {x["candidate_id"] for x in qualified}
        preferred = qualified
        eligible = [min(qualified, key=lambda x:(x["score"][4], x["score"][5], -rates[x["candidate_id"]], x["candidate_id"]))]
    else:
        qualified = [x for x in assessed if x["candidate_id"] and rates[x["candidate_id"]] >= 2*baseline_rate-1e-10 and
                     x["score"][0] == 0 and x["score"][1] <= assessed[0]["score"][1] and all(
                         violations(x["candidate_id"], m) <= violations(0, m) for m in ("saturation_fraction", "input_variation_rate"))]
        preferred = [x for x in qualified if rates[x["candidate_id"]] >= 4*baseline_rate-1e-10]
        eligible = preferred or qualified
    assert set(s["qualified_ids"]) == {x["candidate_id"] for x in qualified}
    assert set(s["eligible_candidate_ids"]) == {x["candidate_id"] for x in eligible}
    assert s["selected_tier"] == (4 if preferred else 2)
    assert min(eligible, key=lambda x:(*x["score"], x["candidate_id"]))["candidate_id"] == s["candidate"]["candidate_id"]
    dense = []
    certificates = []
    round_name = root.name.rsplit("-", 1)[-1]
    for label, parameters in (("r3", s["baseline"]["parameters"]), (round_name, s["candidate"]["parameters"])):
        points = []
        for mass in np.linspace(.5, 1.8, 81):
            for delay in range(16):
                a = physical_matrix(float(mass), delay, parameters, .02, base["plant"])
                rho = float(max(abs(np.linalg.eigvals(a))))
                assert rho < 1.-1e-8
                points.append(dict(mass_kg=float(mass), delay_s=delay*.02, radius=rho, decay_rate_per_s=-math.log(rho)/.02))
        dense.append(dict(role=label, points=points, worst=min(points, key=lambda p:p["decay_rate_per_s"])))
        # Separate positive definite P for each original finite grid point.
        # Fixed scales: q .5 m, v .5 m/s (1s display scale), I 5N, y .5m, dy .5m/s, histories .5m.
        alpha = min(p["decay_rate_per_s"] for p in points)/2.
        q = math.exp(-alpha*.02)
        for mass in (.5, .825, 1.15, 1.475, 1.8):
            for delay in range(16):
                a = physical_matrix(mass, delay, parameters, .02, base["plant"])
                scales = np.array([.5, .5]+([5.] if parameters["ki"] else [])+[.5, .5]+[.5]*delay)
                normalized = a*scales[None, :]/scales[:, None]
                scaled = normalized/q
                raw_p = solve_discrete_lyapunov(scaled.T, np.eye(len(a)), method="bilinear")
                asymmetry = float(np.linalg.norm(raw_p-raw_p.T)/np.linalg.norm(raw_p))
                p = (raw_p+raw_p.T)/2.
                res = scaled.T@p@scaled-p+np.eye(len(a))
                residual = float(np.linalg.norm(res)/max(1., np.linalg.norm(p)))
                norm = np.linalg.norm(p, 2)
                margin = q*q*p-normalized.T@p@normalized
                eig_p = np.linalg.eigvalsh(p)
                mineig_margin = float(min(np.linalg.eigvalsh((margin+margin.T)/2))/norm)
                assert asymmetry < 1e-8 and residual < 1e-8 and min(eig_p)/norm > 1e-10 and mineig_margin > 1e-10
                certificates.append(dict(role=label, mass_kg=mass, delay_samples=delay, state_scale=scales.tolist(),
                    state_order=["position_m", "velocity_m_s"]+(["integral_N"] if parameters["ki"] else [])+["previous_measurement_m", "filtered_derivative_m_s"]+[f"history_{i}_m" for i in range(delay)],
                    P=p.tolist(), alpha_per_s=alpha, symmetry_error=asymmetry, relative_residual=residual,
                    positive_definite_min_relative=float(min(eig_p)/norm), decay_inequality_min_relative=mineig_margin,
                    condition_number=float(max(eig_p)/min(eig_p)), numerically_verified=True))
    recovery = root/"recovery"
    for name, h in read(recovery/"checksums.json").items():
        assert hashlib.sha256((recovery/name).read_bytes()).hexdigest() == h
    assert (root/"search/selection.json").read_bytes() == (recovery/"selection.json").read_bytes()
    summaries = read(recovery/"recovery-summary.json")["cases"]
    rrecords = read(recovery/"results.json")
    for r in rrecords:
        with (recovery/r["trace_file"]).open(encoding="utf8", newline="") as stream: raw = list(csv.DictReader(stream))
        rows = [{k:(float(v) if v else "") for k,v in row.items() if k not in ("action_taken", "transition_completed")} for row in raw]
        check_pid(rows, r, read(recovery/r["input_file"])["payload"])
        summary = next(x for x in summaries if x["case_id"] == r["case_id"])
        assert len(rows) == 6001 and r["metrics"]["status"] == "completed"
        release = summary["release_s"]
        outside = [x["time_s"] for x in rows if x["time_s"] >= release and abs(x["reference"]-x["output"]) > .01]
        expected = max(outside)+.02 if outside and max(outside) < 119.98 else (release if not outside else None)
        assert summary["sustained_band_entry_s"] == expected
        assert summary["final_10s_max_abs_error"] == max(abs(x["reference"]-x["output"]) for x in rows if x["time_s"] >= 110.)
    result = dict(passed=True, environment=dict(python=platform.python_version(), numpy=np.__version__, scipy=scipy.__version__),
                  selection_sha256=hashlib.sha256((root/"search/selection.json").read_bytes()).hexdigest(),
                  matrices_compared=count, max_radius_difference=max_difference, selected_tier=s["selected_tier"],
                  dense_grid=dense, per_point_certificates=certificates, recovery_pid_checks=len(rrecords),
                  scope="finite fixed-delay unsaturated checks; individual P, no common/switching or saturation certificate; nonlinear checks are finite observations",
                  scipy_lyapunov_reference="https://docs.scipy.org/doc/scipy/reference/generated/scipy.linalg.solve_discrete_lyapunov.html",
                  script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    output.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf8")
    print(json.dumps({k:v for k,v in result.items() if k not in ("dense_grid", "per_point_certificates")}))
    print("dense worst", [(g["role"],g["worst"]) for g in dense])


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a=p.parse_args()
    main(a.root,a.output)
