"""Independently audit the 04 raw logs and their four-column projections on Python 3.9."""
import csv
import hashlib
import io
import json
import math
import os
import random
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs/log-diagnosis-04"
sys.path.insert(0, str(ROOT / "innovation"))
# Independent controller/observer implementation, including its own nominal presets.
from independent import PRESETS, oracle
import numpy as np
from scipy.signal import cont2discrete

DT = .02
N = 600
STAGES = ("source", "normal", "bias_small", "bias_large", "delay_small", "delay_large",
          "load_small", "load_large", "friction_small", "friction_large")
RAW = ("time_s", "reference", "output", "measurement", "requested_input", "applied_input",
       "disturbance")
KEEP = (0, 1, 3, 5)
SIGNALS = tuple(RAW[j] for j in KEEP)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def verify_files(base, manifest):
    if not manifest:
        raise ValueError("Empty input manifest")
    for name, expected in manifest.items():
        path = (base / name).resolve()
        path.relative_to(base)
        if sha(path.read_bytes()) != expected:
            raise ValueError("Evidence changed: " + name)


def load_table(name, header, manifest):
    data = (OUT / name).read_bytes()
    manifest[name] = sha(data)
    reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    if tuple(next(reader, ())) != header:
        raise ValueError("Unexpected CSV header: " + name)
    values = np.asarray(list(reader), dtype=float)
    if values.shape != (N, len(header)) or not np.isfinite(values).all():
        raise ValueError("Incorrect shape or non-finite data: " + name)
    return values


@lru_cache(maxsize=512)
def physics(mass, damping):
    # Exact ZOH discretization of m*x'' + damping*x' + 4*x = applied + disturbance.
    a = np.array([[0., 1.], [-4. / mass, -damping / mass]])
    b = np.array([[0.], [1. / mass]])
    ad, bd = cont2discrete((a, b, np.eye(2), np.zeros((2, 1))), DT, method="zoh")[:2]
    return tuple(float(v) for v in (*ad.ravel(), *bd[:, 0]))


def audit_one(run):
    tag = run["id"]
    hashes = {}
    raw = load_table("raw/" + tag + ".csv", RAW, hashes)
    signals = load_table("signals/" + tag + ".csv", SIGNALS, hashes)
    if not np.array_equal(raw[:, KEEP], signals):
        raise ValueError(tag + " stripped signal values differ from the raw log")
    delay = run["delay"]
    if type(delay) is not int or not 0 <= delay < N:
        raise ValueError(tag + " invalid physical measurement delay")
    if not all(math.isfinite(run[k]) for k in ("mass", "damping", "amplitude", "bias")):
        raise ValueError(tag + " non-finite physical parameters")
    ctl = oracle(PRESETS[run["method"]], DT, delay)
    a, b, c, d, g, h = physics(run["mass"], run["damping"])
    rng = random.Random(run["seed"])
    samples = []
    start = run["start"]
    end = start + run["width"]
    x = v = 0.
    worst_position = worst_measurement = worst_request = worst_actuator = 0.
    for k, (time_s, ref, out, received, requested, applied, load) in enumerate(raw.tolist()):
        force = run["amplitude"] if start <= k < end else 0.
        if (abs(time_s - k * DT) > 1e-11 or ref != (0. if k < 25 else .5)
                or abs(load - force) > 1e-12):
            raise ValueError(f"{tag} sample {k}: time, reference or disturbance mismatch")
        # Verify measurement transport against the recorded position, independently of
        # any numerical differences between the two plant discretizations.
        samples.append(out + rng.gauss(0., .005) + run["bias"])
        arrival = samples[k - delay] if k >= delay else 0.
        expected_request = ctl.request(ref, received)
        clipped = max(-5., min(5., requested))
        pos_err = abs(x - out)
        sensor_err = abs(arrival - received)
        cmd_err = abs(expected_request - requested)
        act_err = abs(clipped - applied)
        if not (pos_err <= 1e-9 and sensor_err <= 1e-11 and cmd_err <= 1e-7
                and act_err <= 1e-12 and abs(applied) <= 5.):
            raise ValueError(f"{tag} sample {k}: position, arrival, request, actuator errors "
                             f"{pos_err}, {sensor_err}, {cmd_err}, {act_err}")
        worst_position = max(worst_position, pos_err)
        worst_measurement = max(worst_measurement, sensor_err)
        worst_request = max(worst_request, cmd_err)
        worst_actuator = max(worst_actuator, act_err)
        # Use the verified pair to avoid changing conditional integration on an
        # unclipped command because of a roundoff difference in the independent oracle.
        ctl.requested = requested
        ctl.commit(applied)
        u = applied + force
        x, v = a*x + b*v + g*u, c*x + d*v + h*u
    errors = dict(position_m=worst_position, measurement_m=worst_measurement,
                  requested_N=worst_request, applied_N=worst_actuator)
    return hashes, errors


def audit():
    frozen_bytes = (OUT / "frozen.json").read_bytes()
    plan_bytes = (OUT / "plan.json").read_bytes()
    manifest = {"frozen.json": sha(frozen_bytes), "plan.json": sha(plan_bytes)}
    frozen = json.loads(frozen_bytes.decode("utf-8-sig"))
    plan = json.loads(plan_bytes.decode("utf-8-sig"))
    if plan["frozen_sha256"] != manifest["frozen.json"]:
        raise ValueError("Plan references another frozen method")
    verify_files(ROOT, frozen["files"])
    runs = plan["runs"]
    expected = {(i, stage) for i in range(240) for stage in STAGES}
    if len(runs) != 2400 or {(r["index"], r["stage"]) for r in runs} != expected:
        raise ValueError("Expected all 240 cases and ten stages, exactly once each")
    ids = {r["id"] for r in runs}
    if len(ids) != len(runs) or any(not re.fullmatch(r"[0-9]{4}", tag) for tag in ids):
        raise ValueError("Invalid or duplicated file identifiers")
    if any(r["method"] not in ("PID_aw", "PI") for r in runs):
        raise ValueError("Unexpected controller")
    for folder in ("raw", "signals"):
        if {p.name for p in (OUT / folder).glob("*.csv")} != {tag + ".csv" for tag in ids}:
            raise ValueError("Missing or extra CSVs in " + folder)
    maxima = {}
    with ProcessPoolExecutor(max_workers=min(8, os.cpu_count() or 1)) as workers:
        results = workers.map(audit_one, runs, chunksize=8)
        for count, (hashes, errors) in enumerate(results, 1):
            manifest.update(hashes)
            for key, value in errors.items():
                maxima[key] = max(maxima.get(key, 0.), value)
            if count % 400 == 0:
                print("Audited", count, "/", len(runs), flush=True)
    verify_files(ROOT, frozen["files"])
    verify_files(OUT, manifest)
    report = dict(passed=True, runs=len(runs), samples=len(runs)*N, max_abs=maxima,
                  python=sys.version.split()[0], files=manifest)
    target = OUT / "raw-check.json"
    if target.exists():
        if json.loads(target.read_text(encoding="utf-8-sig")) != report:
            raise ValueError("Preserving a different existing raw-check.json")
    else:
        body = json.dumps(report, indent=2, allow_nan=False, sort_keys=True) + "\n"
        with target.open("x", encoding="utf-8") as stream:
            stream.write(body)
    print("Verified", report["samples"], "samples", maxima, flush=True)


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 9):
        raise RuntimeError("Run this independent audit with the separate Python 3.9 interpreter")
    audit()
