"""Independent 04B physical, signal, classification and hypothesis-specific mass audit."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import product
import math
import random
import sys

import audit_raw as raw
import audit_decisions as decisions
from audit_plan import ROOT, STRATA, fingerprint, read, sha
from independent import emit, np, rows, verify

HOME = ROOT / "outputs/log-diagnosis-04b"
OLD = HOME.with_name("log-diagnosis-04") / "observed-after-diagnosis.json"
AFTER = "observed-after-transfer.json"
EXTRAS = ("lag_mass", "friction_mass", "refit_lag", "lag_rms_mm", "friction_rms_mm")


def setup():
    raw.OUT = decisions.HOME = HOME
    decisions.log.cache_clear()


def design():
    rng = random.Random(401101)
    tags = [f"{i:04d}" for i in range(960)]
    random.Random(401102).shuffle(tags)
    prior = read(OLD)
    assert len(prior) == 11230
    runs, labels = [], []
    for i, (d, band, bounds, sign) in enumerate(product(range(1, 5), range(3), STRATA, (1, -1))):
        m = .5 + 1.3 * (band + rng.random()) / 3
        a = rng.uniform(*bounds) if bounds else 0.
        t, w = rng.randrange(60, 391), rng.randrange(30, 121)
        change = .035 * (-1 if a > 0 else 1 if a < 0 else sign)
        variants = (
            ("source", dict(method="PID_aw", seed=402001+i)), ("normal", {}),
            ("bias_medium", dict(bias=.003*sign)), ("delay_minus", dict(delay=d-1)),
            ("delay_plus", dict(delay=d+1)), ("load_medium", dict(amplitude=a+change)),
            ("friction_low", dict(damping=.63)), ("friction_high", dict(damping=.72)))
        for stage, patch in variants:
            tag = tags[len(runs)]
            r = dict(id=tag, index=i, stage=stage, method="PI", mass=m, declared=d, delay=d,
                     amplitude=a, start=t, width=w, seed=403001+i, bias=0., damping=.6)
            r.update(patch)
            h = r["input_sha256"] = fingerprint(r)
            assert h not in prior
            prior[h] = "log-diagnosis-04b/" + tag
            runs.append(r)
            if stage != "source":
                labels.append(dict(index=i, stage=stage, truth=stage.split("_")[0],
                                   source=tags[8*i], target=tag, declared=d))
    assert len(prior) == 12190 and prior == read(HOME / AFTER)
    assert labels == read(HOME / "key.json")
    jobs = [{k: r[k] for k in ("source", "target", "declared")} for r in labels]
    random.Random(401103).shuffle(jobs)
    assert jobs == read(HOME / "jobs.json")
    return runs, labels, jobs


def check_pair(row):
    errors = decisions.check_one(row)
    if row["profile"] not in ("delay", "friction"):
        assert row["refined"] == row["profile"] and all(row[k] == "" for k in EXTRAS)
        return errors
    ya, ua = decisions.log(row["source"])
    yb, ub = decisions.log(row["target"])
    d = int(row["declared"])
    kernel = decisions.transfer_bank()

    def apply(force):
        return np.fft.irfft(kernel * np.fft.rfft(force, 1200), 1200)[:, 5:595]

    anchor = apply(ub - ua) + ya[d+5:d+595]
    lag, best = None, math.inf
    for q in range(6):
        if q == d:
            continue
        sse = np.linalg.norm(yb[q+5:q+595] - anchor, axis=1) ** 2
        j = int(sse.argmin())
        if sse[j] < best:
            lag, best, left = q, float(sse[j]), (200+j)/400.
    r = yb[d+5:d+595] - anchor
    v = apply(50. * np.diff(yb[d:d+595]))
    norm = np.einsum("ij,ij->i", v, v)
    assert np.all(norm > 0)
    delta = np.clip(-np.einsum("ij,ij->i", v, r) / norm, 0., .6)
    friction = np.linalg.norm(r + delta[:, None]*v, axis=1)
    j = int(friction.argmin())
    delay_mm = 1000 * math.sqrt(best / 590)
    friction_mm = float(friction[j]) * 1000 / math.sqrt(590)
    assert int(row["refit_lag"]) == lag
    assert abs(float(row["lag_mass"]) - left) < 1e-12
    assert abs(float(row["friction_mass"]) - (200+j)/400.) < 1e-12
    for name, value in (("lag_rms_mm", delay_mm), ("friction_rms_mm", friction_mm)):
        errors[name] = abs(float(row[name]) - value)
        assert errors[name] < 1e-7, (row["target"], name, errors[name])
    assert row["refined"] == ("delay" if delay_mm <= friction_mm else "friction")
    return errors


def audit(workers):
    names = ("frozen.json", "plan.json", "jobs.json", "key.json", AFTER, "simulations.json",
             "decisions.json", "pairs.csv", "groups.csv", "summary.json")
    files = {k: sha(HOME / k) for k in names}
    verify(read(HOME / "frozen.json")["files"])
    runs, labels, jobs = design()
    plan = read(HOME / "plan.json")
    assert plan["runs"] == runs and plan["frozen_sha256"] == files["frozen.json"]
    assert plan["prior"] == 11230 and plan["overlap"] == 0
    sealed = read(HOME / "decisions.json")
    assert sealed["frozen_sha256"] == files["frozen.json"]
    assert sealed["simulation_sha256"] == files["simulations.json"]
    data = rows(HOME / "pairs.csv")
    assert len(data) == len(labels) == len(sealed["records"]) == 840
    lookup = {}
    for task, pred in zip(jobs, sealed["records"]):
        assert all(pred[k] == v for k, v in task.items())
        assert not {"index", "stage", "truth"}.intersection(pred)
        lookup[pred["target"]] = pred
    for lab, row in zip(labels, data):
        expected = dict(lab, **lookup.pop(lab["target"]))
        assert row == {k: str(v) for k, v in expected.items()}
    assert not lookup
    maxima = {}
    with ProcessPoolExecutor(max_workers=workers, initializer=setup) as pool:
        for hashes, errs in pool.map(raw.audit_one, runs, chunksize=8):
            files.update(hashes)
            for k, v in errs.items():
                maxima[k] = max(maxima.get(k, 0.), v)
        print("Verified 960 simulations and stripped logs", flush=True)
        for errs in pool.map(check_pair, data, chunksize=7):
            for k, v in errs.items():
                maxima[k] = max(maxima.get(k, 0.), v)
    summary = read(HOME / "summary.json")
    verify(summary["files"])
    verify(read(HOME / "simulations.json")["files"])
    groups = rows(HOME / "groups.csv")
    assert groups == [{k: str(v) for k, v in g.items()} for g in summary["groups"]]
    for group in summary["groups"]:
        label = group["stage"]
        g = [r for r in data if label in ("all", r["stage"]) or
             (label == "delay_or_friction" and r["truth"] in ("delay", "friction"))]
        assert group["n"] == len(g) > 0
        for method in ("profile", "refined"):
            assert group[method] == sum(r[method] == r["truth"] for r in g)
        assert group["fixed"] == sum(r["profile"] != r["truth"] == r["refined"] for r in g)
        assert group["worse"] == sum(r["profile"] == r["truth"] != r["refined"] for r in g)
    for method in ("profile", "refined"):
        recalls = []
        for label in decisions.LABELS:
            group = [r for r in data if r["truth"] == label]
            recalls.append(sum(r[method] == label for r in group) / len(group))
        assert abs(summary["balanced_accuracy"][method] - math.fsum(recalls)/5) < 1e-12
    raw.verify_files(HOME, files)
    verify(read(HOME / "frozen.json")["files"])
    report = dict(passed=True, runs=len(runs), pairs=len(data), files=files,
                  previous=11230, observed=12190, overlap=0, python=sys.version.split()[0],
                  selected=sum(r["profile"] in ("delay", "friction") for r in data),
                  switched=sum(r["profile"] != r["refined"] for r in data), max_abs=maxima,
                  scope="All inputs, raw logs, original decisions (gate provided), refits and counts.")
    emit(HOME / "transfer-check.json", report)
    print("Verified 840 decisions", report["selected"], report["switched"], maxima)


if __name__ == "__main__":
    if not __debug__ or sys.version_info[:2] != (3, 9):
        raise RuntimeError("Run with Python 3.9 and assertions enabled")
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=6)
    audit(parser.parse_args().workers)
