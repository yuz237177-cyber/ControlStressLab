"""Reconstruct design, trajectories, decisions and cost comparison without study_weak."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import product
import hashlib
import json
import math
import random
import sys

import audit_raw as raw
import audit_decisions as dec
from audit_plan import ROOT, STRATA, read, sha
from independent import emit, impulse, np, oracle, rows, verify

HOME = ROOT / "outputs/log-weak-05"
CAL, TEST = HOME / "calibration", HOME / "validation"
LOCK = HOME / "thresholds.json"
REGIMES = ("white", "ar80")
KEYS = ("a", "b", "a2", "b2", "delay")
METHODS = ("legacy", "raw", "single", "selective", "all_negative")


def noise(row):
    gen = random.Random(row["seed"])
    values = [gen.gauss(0., .005) for _ in range(601)]
    if row["noise"] == "white":
        return values
    colored = [values[0]]
    for x in values[1:]:
        colored.append(.6 * x + .8 * colored[-1])
    return colored


def fingerprint(row):
    t, w = row["start"], row["width"]
    sig = [0.] * 601
    sig[t:t+w] = [row["amplitude"]] * w
    d = dict(model="second_order", dt_s=.02, duration_s=12., input_limit=5.,
             plant=dict(mass_kg=row["mass"], stiffness_N_m=4., damping_N_s_m=.6,
                        initial_output=0., initial_velocity_m_s=0.),
             reference=[0.] * 25 + [.5] * 576, measurement_delay_s=row["delay"] / 50.,
             disturbance=sig, noise=noise(row))
    if row["bias"]:
        d["sensor_bias_m"] = row["bias"]
    return hashlib.sha256(json.dumps(d, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def reconstruction(folder):
    cal = folder == CAL
    seed = 421000 if cal else 431000
    size = 1920 if cal else 3840
    if cal:
        seen = set()
        for f in ("observed-before.txt", "observed-04.txt"):
            seen.update((ROOT / "diagnosis" / f).read_text().splitlines())
        assert len(seen) == 13150
    else:
        seen = set(read(CAL / "observed.json"))
        assert len(seen) == 15070
    gen = random.Random(seed + 1)
    tags = [f"{i:04d}" for i in range(size)]
    random.Random(seed + 2).shuffle(tags)
    runs, labels = [], []
    stages = ("source", "normal") if cal else ("source", "normal", "bias", "load")
    for i, (lag, size_band, limits, sign) in enumerate(product(range(6), range(4), STRATA, (1, -1))):
        mass = .5 + 1.3 * (size_band + gen.random()) / 4.
        a = gen.uniform(*limits) if limits else 0.
        start, width = gen.randrange(60, 391), gen.randrange(30, 121)
        polarity = -1 if a > 0 else 1 if a < 0 else sign
        for regime in REGIMES:
            first = len(runs)
            for rep, stage in product(range(2), stages):
                tag = tags[len(runs)]
                r = dict(id=tag, noise=regime, stage=stage, rep=rep, index=i, mass=mass,
                         delay=lag, start=start, width=width, damping=.6,
                         method="PID_aw" if stage == "source" else "PI",
                         seed=seed + (1000 if stage == "source" else 2000) + i * 2 + rep,
                         amplitude=a + polarity * .02 if stage == "load" else a,
                         bias=sign * .002 if stage == "bias" else 0.)
                h = fingerprint(r)
                assert h not in seen
                seen.add(h)
                runs.append(dict(**r, input_sha256=h))
            for j, truth in enumerate(stages[1:], 1):
                labels.append(dict(index=i, truth=truth, noise=regime, delay=lag,
                                   a=tags[first], b=tags[first+j],
                                   a2=tags[first+len(stages)], b2=tags[first+len(stages)+j]))
    jobs = [{k: r[k] for k in KEYS} for r in labels]
    random.Random(seed + 3).shuffle(jobs)
    assert len(runs) == size and seen == set(read(folder / "observed.json"))
    assert jobs == read(folder / "jobs.json") and labels == read(folder / "labels.json")
    return runs, jobs, labels, len(seen)


def worker(folder):
    raw.OUT = folder
    dec.HOME = folder


def replay(row):
    hashes = {}
    tag = row["id"] + ".csv"
    full = raw.load_table("raw/" + tag, raw.RAW, hashes)
    data = raw.load_table("signals/" + tag, raw.SIGNALS, hashes)
    assert np.array_equal(full[:, raw.KEEP], data)
    lag = row["delay"]
    a, b, c, d, g, h = raw.physics(row["mass"], .6)
    ctl = oracle(raw.PRESETS[row["method"]], .02, lag)
    errors = [0.] * 4
    eps = noise(row)
    x = v = 0.
    for k, (t, ref, y, z, req, u, load) in enumerate(full.tolist()):
        f = row["amplitude"] if row["start"] <= k < row["start"] + row["width"] else 0.
        assert abs(t - .02 * k) < 1e-11 and ref == (0. if k < 25 else .5) and f == load
        assert abs(u) <= 5. and abs(y) < 20.
        delayed = full[k - lag, 2] + eps[k - lag] + row["bias"] if k >= lag else 0.
        request = ctl.request(ref, z)
        dev = (abs(y - x), abs(z - delayed), abs(req - request), abs(u - min(5., max(-5., req))))
        errors = [max(s, t) for s, t in zip(errors, dev)]
        ctl.requested = req
        ctl.commit(u)
        x, v = a*x + b*v + g*(u+f), c*x + d*v + h*(u+f)
    assert all(e <= tol for e, tol in zip(errors, (1e-9, 1e-11, 1e-7, 1e-12))), (tag, errors)
    return hashes, dict(zip(("position", "measurement", "requested", "applied"), errors))


def evidence(ya, ua, yb, ub, lag, n):
    du = ub - ua
    difference = yb[5+lag:595+lag] - ya[5+lag:595+lag]
    m = dec.fit_mass(du, difference)
    _, g, best, _ = dec.explain(ya, yb, du, lag, m)
    r = difference - np.convolve(du, impulse(m))[5:595]
    variation = math.fsum(float(x)**2 for x in np.diff(r)) / 589
    rho = min(.95, max(0., 1. - n * variation / (4 * .005**2)))
    s = g * math.sqrt(n) / math.sqrt((1 + rho) / (1 - rho))
    return dict(mass=m, hypothesis=best, gain=g, score=s, rho=rho)


def assess_pair(row):
    a, b, a2, b2 = [dec.log(row[k]) for k in KEYS[:4]]
    lag = int(row["delay"])
    one = evidence(*a, *b, lag, 1)
    averaged = [(x + y) * .5 for x, y in zip(a + b, a2 + b2)]
    two = evidence(*averaged, lag, 2)
    errors = {}
    for output, suffix in ((one, ""), (two, "2")):
        for k, v in output.items():
            actual = row[k + suffix]
            if k == "hypothesis":
                assert actual == v
            else:
                err = abs(float(actual) - v)
                assert err < 1e-7 and (k != "mass" or err < 1e-12), (row["b"], k, err)
                errors[k] = max(errors.get(k, 0.), err)
    return one, two, errors


def check_calibration(records, values):
    assigned = read(LOCK)
    verify(assigned["files"])
    assert assigned["freeze"] == sha(HOME / "frozen.json")
    for z in REGIMES:
        pairs = [v for r, v in zip(records, values) if r["noise"] == z]
        assert len(pairs) == 240
        raw_g = sorted(once["gain"] for once, twice in pairs)
        adjusted = sorted(once["score"] for once, twice in pairs)
        upper = sorted(max(once["score"], twice["score"]) for once, twice in pairs)
        for key, computed in zip(("A", "L", "U"), (raw_g[238], adjusted[143], upper[238])):
            assert abs(computed - assigned["stats"][z][key]) < 1e-7
    for k in ("A", "L", "U"):
        assert assigned["thresholds"][k] == max(assigned["stats"][z][k] for z in REGIMES)
    return assigned["thresholds"]


def check_validation(records, values):
    cut = read(LOCK)["thresholds"]
    for row, (one, two) in zip(records, values):
        base = one["hypothesis"]
        single = base if one["score"] > cut["U"] else "normal"
        request = single == "normal" and one["score"] > cut["L"]
        backup = two["hypothesis"] if two["score"] > cut["U"] else "normal"
        candidates = (base if one["gain"] > 5 else "normal",
                      base if one["gain"] > cut["A"] else "normal", single,
                      backup if request else single, backup if single == "normal" else single)
        assert int(row["repeat"]) == int(request) and tuple(row[k] for k in METHODS) == candidates
    tot = sum(int(r["repeat"]) for r in records)
    unresolved = sum(r["single"] == "normal" for r in records)
    p = tot / unresolved if unresolved else 0.
    stats = read(HOME / "summary.json")
    assert tot == stats["repeats"] and unresolved == stats["eligible"] and p == stats["p"]
    errors = [r for r in records if r["selective"] != r["truth"]]
    assert len(errors) == stats["selective_errors"]
    if errors:
        assert errors == rows(TEST / "errors.csv")
    table = rows(TEST / "groups.csv")
    axes = list(product((*REGIMES, "both"), ("normal", "bias", "load", "weak", "all"),
                        (*METHODS, "uniform_expected")))
    assert len(table) == len(axes) == 90
    for entry, (regime, truth, method) in zip(table, axes):
        assert (entry["noise"], entry["truth"], entry["method"]) == (regime, truth, method)
        subset = [r for r in records if (regime == "both" or regime == r["noise"]) and
                  (truth == "all" or truth == r["truth"] or truth == "weak" and r["truth"] != "normal")]
        assert len(subset) == int(entry["n"])
        sums = [0.] * 5
        for r in subset:
            mix = (("single", 1. - p), ("all_negative", p)) if method == "uniform_expected" else ((method, 1.),)
            for m, weight in mix:
                y, v = r["truth"], r[m]
                charge = int(r["repeat"]) if m == "selective" else int(m == "all_negative" and r["single"] == "normal")
                outcome = (y == v, y == "normal" != v, v == "normal" != y,
                           v != y and "normal" not in (v, y), charge)
                for j, value in enumerate(outcome):
                    sums[j] += value * weight
        for k, target in zip(("correct", "false_alarm", "miss", "wrong_cause", "repeats"), sums):
            assert abs(float(entry[k]) - target) < 1e-8, (k, target, entry)
        if regime != "both" and truth == "normal" and method in METHODS:
            assert sums[1] == stats["false_alarms"][method][regime]
    advantage = 0.
    for r in records:
        if r["truth"] != "normal":
            advantage += ((r["selective"] == r["truth"]) - (1-p)*(r["single"] == r["truth"])
                          - p*(r["all_negative"] == r["truth"]))
    assert abs(advantage - stats["advantage"]) < 1e-8
    ok = max(stats["false_alarms"]["selective"].values()) <= 4 and tot <= 720 and advantage > 0
    assert stats["supported"] == ok
    verify(stats["files"])
    return dict(advantage=advantage, supported=ok, repeats=tot, errors=len(errors))


def audit(folder, workers):
    frozen = HOME / "frozen.json"
    verify(read(frozen)["files"])
    verify(read(LOCK)["files"])
    assert read(LOCK)["freeze"] == sha(frozen)
    if folder == TEST:
        receipt = read(CAL / "check.json")
        assert receipt["passed"]
        verify(receipt["files"])
    names = ["plan.json", "runs.json", "observed.json", "jobs.json", "labels.json", "decisions.json", "pairs.csv"]
    if folder == TEST:
        names += ["groups.csv"]
        if (folder / "errors.csv").exists():
            names += ["errors.csv"]
    files = {p.relative_to(ROOT).as_posix(): sha(p) for p in [frozen, LOCK] + [folder / n for n in names]}
    if folder == TEST:
        for path in (CAL / "check.json", HOME / "summary.json"):
            files[path.relative_to(ROOT).as_posix()] = sha(path)
    plan = read(folder / "plan.json")
    saved = read(folder / "decisions.json")
    runs, jobs, labels, seen = reconstruction(folder)
    assert saved["freeze"] == plan["frozen"] == sha(frozen)
    assert saved["simulations"] == sha(folder / "runs.json")
    assert plan["runs"] == runs and plan["prior"] == seen - len(runs) and plan["overlap"] == 0
    assert plan["lock"] == (None if folder == CAL else sha(LOCK))
    assert saved["cut"] == (None if folder == CAL else read(LOCK)["thresholds"])
    records = rows(folder / "pairs.csv")
    assert len(records) == len(saved["results"]) == len(jobs)
    predictions = {}
    for job, pred in zip(jobs, saved["results"]):
        assert all(pred[k] == job[k] for k in KEYS)
        assert not {"noise", "truth", "index"}.intersection(pred)
        predictions[job["b"]] = pred
    for label, row in zip(labels, records):
        full = {**label, **predictions.pop(label["b"])}
        assert row == {k: str(v) for k, v in full.items()}
    assert not predictions
    listing = read(folder / "runs.json")
    assert listing["n"] == len(runs)
    verified = {n: sha(folder / n) for n in ("plan.json", "jobs.json", "labels.json", "observed.json")}
    for group in ("signals", "raw"):
        assert {p.stem for p in (folder / group).glob("*.csv")} == {r["id"] for r in runs}
    peak, values = {}, []
    with ProcessPoolExecutor(max_workers=workers, initializer=worker, initargs=(folder,)) as pool:
        for i, (hashes, errors) in enumerate(pool.map(replay, runs, chunksize=8), 1):
            verified.update(hashes)
            for key, val in errors.items():
                peak[key] = max(peak.get(key, 0.), float(val))
            if i % 960 == 0:
                print("replayed", i, flush=True)
        assert listing["files"] == {(folder / name).relative_to(ROOT).as_posix(): h for name, h in verified.items()}
        for one, two, errors in pool.map(assess_pair, records, chunksize=6):
            values.append((one, two))
            for key, val in errors.items():
                peak[key] = max(peak.get(key, 0.), float(val))
    outcomes = (check_calibration if folder == CAL else check_validation)(records, values)
    verify(files)
    verify(listing["files"])
    verify(read(frozen)["files"])
    report = dict(passed=True, files=files, python=sys.version.split()[0], max_abs=peak, runs=len(runs),
                  observed=seen, overlap=0, tasks=len(jobs), samples=600 * len(runs), outcomes=outcomes)
    emit(folder / "check.json", report)
    print("Verified", len(jobs), "tasks", outcomes, peak, flush=True)


if __name__ == "__main__":
    if not __debug__ or sys.version_info[:2] != (3, 9):
        raise RuntimeError("Use the independent Python 3.9 interpreter with assertions enabled")
    cli = argparse.ArgumentParser()
    cli.add_argument("stage", choices=["calibration", "validation"])
    cli.add_argument("--workers", type=int, choices=range(1, 9), default=6)
    args = cli.parse_args()
    audit(HOME / args.stage, args.workers)
