"""Independent 3.9 replay of the six methods, both measurement channels and fixture faults."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
from itertools import product
import json
import math
import random
import sys

import audit_weak as old
from audit_plan import ROOT, STRATA, read, sha
from independent import emit, impulse, np, oracle, rows, verify

HOME = ROOT / "outputs/log-zero-06"
CUT = read(ROOT / "reports/log-weak-05/checks.json")["thresholds"]
STATES = ("normal", "bias", "drift", "load")
OPTIONS = ("single05", "selective05", "repeat24", "zero6", "zero24", "guard24")
Z = ("zero6", "zero24", "guard24")
REGIMES = ("white", "ar80")
FIELDS = ("a", "b", "a2", "b2", "z", "delay")


def fingerprint(r):
    if not r["drift"]:
        return old.fingerprint(r)
    force = [0.] * 601
    force[r["start"]:r["start"] + r["width"]] = [r["amplitude"]] * r["width"]
    drift = [i * r["drift"] / 599. for i in range(600)]
    data = dict(model="second_order", dt_s=.02, duration_s=12., input_limit=5.,
                plant=dict(mass_kg=r["mass"], stiffness_N_m=4., damping_N_s_m=.6,
                           initial_output=0., initial_velocity_m_s=0.),
                measurement_delay_s=r["delay"] / 50., reference=[0.] * 25 + [.5] * 576,
                disturbance=force, noise=old.noise(r), sensor_drift_m=drift + [drift[-1]])
    text = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(text.encode()).hexdigest()


def reconstruct():
    seen = set()
    for k in ("before", "04", "05"):
        seen.update((ROOT / "diagnosis" / ("observed-" + k + ".txt")).read_text().splitlines())
    assert len(seen) == 18910
    rng = random.Random(441001)
    ids = [f"{k:04d}" for k in range(4800)]
    random.Random(441002).shuffle(ids)
    runs, zeros, labels = [], [], []
    for i, (delay, band, limits, sign) in enumerate(product(range(6), range(4), STRATA, (1, -1))):
        m = .5 + 1.3 * (band + rng.random()) / 4
        amp = rng.uniform(*limits) if limits else 0.
        start, width = rng.randrange(60, 391), rng.randrange(30, 121)
        delta = .02 * (-1 if amp > 0 else 1 if amp < 0 else sign)
        for regime in REGIMES:
            base = len(runs)
            for rep, stage in product((0, 1), ("source", *STATES)):
                num = ids[len(runs)]
                r = dict(id=num, index=i, noise=regime, rep=rep, stage=stage,
                         method="PID_aw" if stage == "source" else "PI", mass=m, delay=delay,
                         start=start, width=width, damping=.6, amplitude=amp + delta if stage == "load" else amp,
                         seed=(442000 if stage == "source" else 443000) + 2*i + rep,
                         bias=sign*.002 if stage == "bias" else 0., drift=sign*.004 if stage == "drift" else 0.)
                h = fingerprint(r)
                assert h not in seen
                seen.add(h)
                runs.append(dict(**r, input_sha256=h))
                if rep == 0 and stage != "source":
                    zeros.append(dict(id=num, noise=regime, start_seed=444000+i, end_seed=445000+i,
                                      first=r["bias"], last=r["drift"] or r["bias"]))
            for idx in (1, 2, 3, 4, 5):
                j = 1 if idx == 5 else idx
                labels.append(dict(index=i, noise=regime, sign=sign, truth=STATES[j-1], stress=int(idx == 5),
                                   a=ids[base], b=ids[base+j], a2=ids[base+5], b2=ids[base+5+j],
                                   z=ids[base+(2 if idx == 5 else idx)], delay=delay))
    assert seen == set(read(HOME / "observed.json")) and len(seen) == 23710
    jobs = [{k: r[k] for k in FIELDS} for r in labels]
    random.Random(441003).shuffle(jobs)
    assert jobs == read(HOME / "jobs.json") and labels == read(HOME / "labels.json")
    return runs, zeros, jobs, labels


def replay(row):
    if not row["drift"]:
        return old.replay(row)
    raw = old.raw
    hashes = {}
    name = row["id"] + ".csv"
    data = raw.load_table("raw/" + name, raw.RAW, hashes)
    meas = raw.load_table("signals/" + name, raw.SIGNALS, hashes)
    assert np.array_equal(data[:, raw.KEEP], meas)
    lag = row["delay"]
    a, b, c, d, g, h = raw.physics(row["mass"], .6)
    ctl = oracle(raw.PRESETS["PI"], .02, lag)
    eps = old.noise(row)
    maxima = [0.] * 4
    x = v = 0.
    for k, (t, ref, y, z, req, u, load) in enumerate(data.tolist()):
        force = row["amplitude"] if row["start"] <= k < row["start"]+row["width"] else 0.
        assert abs(t - .02*k) < 1e-11 and ref == (0. if k < 25 else .5) and force == load
        assert abs(u) <= 5. and abs(y) < 20.
        j = k - lag
        arrival = data[j, 2] + eps[j] + j * row["drift"] / 599. if j >= 0 else 0.
        err = (abs(y-x), abs(z-arrival), abs(req-ctl.request(ref, z)), abs(u-min(5., max(-5., req))))
        maxima = [max(v0, v1) for v0, v1 in zip(maxima, err)]
        ctl.requested = req
        ctl.commit(u)
        x, v = a*x+b*v+g*(u+load), c*x+d*v+h*(u+load)
    assert all(v <= tol for v, tol in zip(maxima, (1e-9, 1e-11, 1e-7, 1e-12)))
    return hashes, dict(zip(("position", "measurement", "requested", "applied"), maxima))


def check_static(r):
    hashes = {}
    logs = old.raw.load_table("static/" + r["id"] + ".csv", ("time_s", "before_m", "after_m"), hashes)
    assert np.array_equal(logs[:, 0], np.arange(600)/50.)
    for k, (seed, level) in enumerate((("start_seed", "first"), ("end_seed", "last")), 1):
        values = old.noise(dict(seed=r[seed], noise=r["noise"]))[:600]
        assert np.array_equal(logs[:, k], np.asarray(values) + r[level])
    return hashes


def active(a, b, lag, n):
    fit = old.evidence(*a, *b, lag, n)
    diff = b[0][lag+5:lag+595] - a[0][lag+5:lag+595]
    r = diff - np.convolve(b[1] - a[1], impulse(fit["mass"]))[5:595]
    # The normalised projection cancels the ramp's positive scale factor 1/599.
    sigma = math.sqrt(.00005 * (1. + fit["rho"]) / (n * (1. - fit["rho"])))
    idx = np.arange(5, 595)
    constant = math.fsum(r) / math.sqrt(590) / sigma
    slope = math.fsum(r*idx) / math.sqrt(idx @ idx) / sigma
    return fit, constant, slope


def independent_static(series):
    n = len(series)
    p, q = [math.fsum(x)/n for x in series.T]
    ss = math.fsum((x-y)**2 for col in series.T for x, y in zip(col, col[1:]))
    rho = max(0., min(.95, 1. - ss / ((n-1)*.0001)))
    # Sum finite covariance by the row sums of the correlation matrix.
    cumulative = [0.]
    for _ in range(n-1):
        cumulative.append(rho * (1. + cumulative[-1]))
    sigma = .005 * math.sqrt(n + 2 * math.fsum(cumulative)) / n
    c = (p+q)/math.sqrt(2.)/sigma
    d = q/sigma
    dc = abs(c) >= abs(d)
    return dict(before_mm=p*1000., after_mm=q*1000., rho=rho, se_mm=sigma*1000.,
                constant=c, ramp=d, cause="bias" if dc else "drift",
                score=max(abs(c), abs(d)), estimate_mm=(p+q)*500. if dc else q*1000.)


def check_pair(row):
    a, b, a2, b2 = [old.dec.log(row[k]) for k in FIELDS[:4]]
    lag = int(row["delay"])
    initial, c1, d1 = active(a, b, lag, 1)
    def mean(x, y):
        return tuple((u+v)*.5 for u, v in zip(x, y))
    pooled, c2, d2 = active(mean(a, a2), mean(b, b2), lag, 2)
    single = initial["hypothesis"] if initial["score"] > CUT["U"] else "normal"
    backup = pooled["hypothesis"] if pooled["score"] > CUT["U"] else "normal"
    rerun = CUT["L"] < initial["score"] <= CUT["U"]
    alt = backup
    mx = max(abs(c2), abs(d2))
    if mx > 3.30 and (backup in ("normal", "bias") or mx > pooled["score"]):
        alt = "drift" if abs(d2) > abs(c2) else "bias"
    expected = dict(single05=single, selective05=backup if rerun else single, repeat05=int(rerun),
                    repeat24=alt, first_score=initial["score"], first_mass=initial["mass"],
                    first_c=c1, first_d=d1, pooled_score=pooled["score"], pooled_mass=pooled["mass"],
                    pooled_c=c2, pooled_d=d2)
    data = np.loadtxt(HOME / "static" / (row["z"]+".csv"), skiprows=1, delimiter=",")[:, 1:]
    for n, prefix, methods in ((150, "short_", Z[:1]), (600, "long_", Z[1:])):
        test = independent_static(data[:n])
        expected.update({prefix + k: v for k, v in test.items()})
        signed = c1 if test["cause"] == "bias" else d1
        ok = signed > 1.645 if test["estimate_mm"] > 0 else signed < -1.645
        for method in methods:
            accepted = test["score"] > 3.30 and (method != "guard24" or ok)
            expected[method] = test["cause"] if accepted else single
            expected[method+"_used"] = int(accepted)
            expected[method+"_mid_mm"] = (test["estimate_mm"] * (1 if test["cause"] == "bias" else .5)
                                           if accepted else 0.)
    assert set(row) == set(expected) | set(FIELDS) | {"truth", "index", "sign", "noise", "stress"}
    errors = {}
    for key, v in expected.items():
        if isinstance(v, (str, int)):
            assert row[key] == str(v), (row["b"], key, row[key], v)
        else:
            e = abs(float(row[key])-v)
            assert e <= 1e-7, (row["b"], key, e)
            errors[key] = e
    return errors


def check_stats(data, stress, summary):
    errors = [r for r in data if r["truth"] != r["zero24"]]
    assert len(errors) == summary["errors"]
    if errors:
        assert rows(HOME / "errors.csv") == errors
    groups = rows(HOME / "groups.csv")
    axes = list(product((*REGIMES, "both"), (*STATES, "all", "fixture"), OPTIONS))
    assert len(groups) == len(axes)
    fp = {}
    for entry, (noise, state, name) in zip(groups, axes):
        assert (entry["noise"], entry["state"], entry["method"]) == (noise, state, name)
        records = [r for r in (stress if state == "fixture" else data)
                   if noise in ("both", r["noise"]) and state in ("all", "fixture", r["truth"])]
        n = len(records)
        correct = sum(r[name] == r["truth"] for r in records)
        false = sum(r[name] != "normal" == r["truth"] for r in records)
        missed = sum(r[name] == "normal" != r["truth"] for r in records)
        wrong = sum(r[name] != r["truth"] and "normal" not in (r[name],r["truth"]) for r in records)
        sensors = sum({r[name],r["truth"]} <= {"bias","drift"} for r in records)
        cost = sum(24*int(r["repeat05"]) if name == "selective05" else
                   0 if name == "single05" else 6 if name == "zero6" else 24 for r in records)
        targets = (n, correct, false, missed, wrong, sensors, cost)
        fields = ("n", "correct", "false_alarm", "miss", "wrong", "sensor", "extra_seconds")
        assert tuple(int(entry[k]) for k in fields) == targets
        if noise in REGIMES and state == "normal" and name == "zero24":
            fp[noise] = false
    offsets = rows(HOME / "offsets.csv")
    assert len(offsets) == 24
    for row, (regime, label, name) in zip(offsets, product(REGIMES, STATES, Z)):
        assert (row["noise"], row["truth"], row["method"]) == (regime, label, name)
        scores = [abs(float(r[name+"_mid_mm"])-(2*int(r["sign"]) if label in ("bias","drift") else 0))
                  for r in data if r["noise"] == regime and r["truth"] == label]
        assert len(scores) == int(row["n"]) == 240
        values = (math.fsum(scores)/240, np.median(scores), np.quantile(scores, .95), max(scores))
        for k, v in zip(("mean_mm", "median_mm", "p95_mm", "max_mm"),values):
            assert abs(float(row[k])-float(v)) < 1e-10
    matched = [r for r in data if r["noise"] == "ar80" and r["truth"] == "bias"]
    delta = np.array([int(r["zero24"] == "bias") - int(r["repeat24"] == "bias") for r in matched])
    assert len(delta) == 240
    assert int((delta > 0).sum()) == summary["fixed"] and int((delta < 0).sum()) == summary["worse"]
    assert int(delta.sum()) == summary["difference"]
    idx = np.random.default_rng(446000).integers(240, size=(10000, 240))
    bounds = np.quantile(delta[idx].sum(axis=1)/2.4, [.025, .975])
    assert np.allclose(bounds, summary["interval_pp"], atol=1e-10, rtol=0.)
    assert summary["false_alarms"] == fp
    assert summary["supported"] == bool(sum(delta)>0 and max(fp.values())<=4)


def audit(workers):
    verify(read(HOME / "frozen.json")["files"])
    files = {p.name: sha(p) for p in HOME.iterdir()
             if p.is_file() and p.suffix in (".csv", ".json") and p.name != "check.json"
             and p.name not in ("page-check.json", "browser-model.json")}
    plan, saved = read(HOME / "plan.json"), read(HOME / "decisions.json")
    runs, stationary, jobs, labels = reconstruct()
    assert files["frozen.json"] == plan["frozen"] == saved["frozen"]
    assert saved["simulations"] == files["runs.json"]
    assert plan["prior"] == 18910 and plan["overlap"] == 0
    assert plan["runs"] == runs and plan["static"] == stationary
    assert len(saved["results"]) == len(jobs) == 2400
    answers = {}
    for job, pred in zip(jobs, saved["results"]):
        assert all(pred[k] == job[k] for k in FIELDS)
        assert not set(pred).intersection(("truth", "stress", "sign", "noise", "index"))
        answers[pred["b"], pred["z"]] = pred
    main, stress = rows(HOME / "pairs.csv"), rows(HOME / "fixture.csv")
    assert (len(main), len(stress)) == (1920, 480)
    for flag, data in enumerate((main, stress)):
        for row, label in zip(data, [r for r in labels if r["stress"] == flag]):
            record = {**label, **answers.pop((row["b"], row["z"]))}
            assert row == {k:str(v) for k, v in record.items()}
    assert not answers
    rawfiles = {k: files[k] for k in ("plan.json", "jobs.json", "labels.json", "observed.json")}
    errors = {}
    def collect(info):
        for k, v in info.items():
            errors[k] = max(errors.get(k, 0.), float(v))
    with ProcessPoolExecutor(max_workers=workers, initializer=old.worker, initargs=(HOME,)) as pool:
        for i, (hashes, diff) in enumerate(pool.map(replay, runs, chunksize=8),1):
            rawfiles.update(hashes)
            collect(diff)
            if i % 960 == 0:
                print("verified dynamic", i, flush=True)
        for hashes in pool.map(check_static, stationary, chunksize=8):
            rawfiles.update(hashes)
        print("verified zero logs", len(stationary), flush=True)
        for i, diff in enumerate(pool.map(check_pair, main+stress, chunksize=6),1):
            collect(diff)
            if i % 480 == 0:
                print("verified decisions", i, flush=True)
    listing = read(HOME / "runs.json")
    assert listing["n"] == 4800 and listing["static"] == 1920
    assert listing["files"] == {(HOME/k).relative_to(ROOT).as_posix(): v for k,v in rawfiles.items()}
    verify(listing["files"])
    summary = read(HOME / "summary.json")
    verify(summary["files"])
    check_stats(main, stress, summary)
    old.raw.verify_files(HOME, files)
    verify(read(HOME / "frozen.json")["files"])
    report = dict(passed=True, files=files, python=sys.version.split()[0], max_abs=errors, runs=4800,
                  zero_files=1920, dynamic_samples=2880000, zero_readings=2304000,
                  prior=18910, observed=23710, overlap=0, pairs=1920, fixture=480,
                  outcomes={k:v for k,v in summary.items() if k!="files"})
    emit(HOME / "check.json",report)
    print("Independent audit passed", report["outcomes"], flush=True)


if __name__ == "__main__":
    if not __debug__ or sys.version_info[:2] != (3,9):
        raise RuntimeError("Use the independent 3.9 environment with assertions")
    cli = argparse.ArgumentParser()
    cli.add_argument("--workers", type=int, choices=range(1,9), default=6)
    audit(cli.parse_args().workers)
