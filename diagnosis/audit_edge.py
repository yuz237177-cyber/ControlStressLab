"""Independent 04C reconstruction at the five-sample declared delay."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import product
import random
import sys
import audit_transfer as base
from audit_plan import ROOT, STRATA, fingerprint, read, sha
from independent import emit, rows, verify

HOME = ROOT / "outputs/log-diagnosis-04c"
STAGES = ("source", "normal", "bias_small", "delay_minus", "delay_minus_two",
          "load_small", "friction_low", "friction_high")


def setup():
    base.HOME = HOME
    base.setup()


def design():
    rng = random.Random(411101)
    tags = [f"{i:04d}" for i in range(960)]
    random.Random(411102).shuffle(tags)
    prior = read(HOME.with_name("log-diagnosis-04b") / base.AFTER)
    assert len(prior) == 12190
    runs, labels = [], []
    for i, (b, bounds, rep) in enumerate(product(range(4), STRATA, range(6))):
        m = .5 + 1.3 * (b + rng.random()) / 4
        a = rng.uniform(*bounds) if bounds else 0.
        t, w = rng.randrange(60, 391), rng.randrange(30, 121)
        sign = (-1) ** rep
        delta = .02 * (-1 if a > 0 else 1 if a < 0 else sign)
        patches = (dict(method="PID_aw", seed=412001+i), {}, dict(bias=.002*sign),
                   dict(delay=4), dict(delay=3), dict(amplitude=a+delta),
                   dict(damping=.65), dict(damping=.80))
        for stage, patch in zip(STAGES, patches):
            tag = tags[len(runs)]
            r = dict(id=tag, index=i, stage=stage, method="PI", mass=m, declared=5, delay=5,
                     amplitude=a, start=t, width=w, seed=413001+i, bias=0., damping=.6)
            r.update(patch)
            h = r["input_sha256"] = fingerprint(r)
            assert h not in prior
            prior[h] = "log-diagnosis-04c/" + tag
            runs.append(r)
            if stage != "source":
                labels.append(dict(index=i, stage=stage, truth=stage.split("_")[0],
                                   source=tags[8*i], target=tag, declared=5))
    assert len(prior) == 13150 and prior == read(HOME / base.AFTER)
    jobs = [{k: r[k] for k in ("source", "target", "declared")} for r in labels]
    random.Random(411103).shuffle(jobs)
    assert labels == read(HOME / "key.json") and jobs == read(HOME / "jobs.json")
    return runs, labels, jobs


def audit(workers):
    names = ("plan.json", "frozen.json", "key.json", "jobs.json", base.AFTER, "simulations.json",
             "decisions.json", "pairs.csv", "groups.csv", "summary.json")
    files = {k: sha(HOME / k) for k in names}
    verify(read(HOME / "frozen.json")["files"])
    runs, labels, jobs = design()
    plan, sealed = read(HOME / "plan.json"), read(HOME / "decisions.json")
    assert plan["prior"] == 12190 and plan["overlap"] == 0 and plan["runs"] == runs
    assert plan["frozen_sha256"] == sealed["frozen_sha256"] == files["frozen.json"]
    assert sealed["simulation_sha256"] == files["simulations.json"]
    data = rows(HOME / "pairs.csv")
    assert len(data) == len(jobs) == len(sealed["records"]) == 840
    table = {}
    for job, pred in zip(jobs, sealed["records"]):
        assert all(pred[k] == v for k, v in job.items())
        assert not {"index", "stage", "truth"}.intersection(pred)
        table[pred["target"]] = pred
    for label, r in zip(labels, data):
        match = {**label, **table.pop(label["target"])}
        assert r == {k: str(v) for k, v in match.items()}
    maxima = {}
    with ProcessPoolExecutor(max_workers=workers, initializer=setup) as pool:
        for hashes, errors in pool.map(base.raw.audit_one, runs, chunksize=8):
            files.update(hashes)
            for k, v in errors.items():
                maxima[k] = max(maxima.get(k, 0.), v)
        print("Verified 960 simulations", flush=True)
        for errors in pool.map(base.check_pair, data, chunksize=7):
            for k, v in errors.items():
                maxima[k] = max(maxima.get(k, 0.), v)
    summary = read(HOME / "summary.json")
    verify(summary["files"])
    verify(read(HOME / "simulations.json")["files"])
    groups = []
    for s in ("all", "delay_or_friction", *STAGES[1:]):
        g = [r for r in data if s in ("all", r["stage"]) or
             (s == "delay_or_friction" and r["truth"] in ("delay", "friction"))]
        groups.append(dict(stage=s, n=len(g), profile=sum(r["profile"] == r["truth"] for r in g),
                           refined=sum(r["refined"] == r["truth"] for r in g),
                           fixed=sum(r["profile"] != r["truth"] == r["refined"] for r in g),
                           worse=sum(r["profile"] == r["truth"] != r["refined"] for r in g)))
    assert groups == summary["groups"]
    assert rows(HOME / "groups.csv") == [{k: str(v) for k, v in g.items()} for g in groups]
    for method in ("profile", "refined"):
        by_class = [[r for r in data if r["truth"] == label] for label in base.decisions.LABELS]
        macro = sum(sum(r[method] == r["truth"] for r in g) / len(g) for g in by_class) / 5
        assert abs(macro - summary["balanced_accuracy"][method]) < 1e-12
    base.raw.verify_files(HOME, files)
    verify(read(HOME / "frozen.json")["files"])
    report = dict(passed=True, runs=len(runs), pairs=len(data), files=files, max_abs=maxima,
                  previous=12190, observed=13150, overlap=0, python=sys.version.split()[0],
                  selected=sum(r["profile"] in ("delay", "friction") for r in data),
                  switched=sum(r["profile"] != r["refined"] for r in data),
                  scope="04C inputs, physics, stripped logs, decisions (gate supplied), refits and counts.")
    emit(HOME / "transfer-check.json", report)
    print("Verified 840 edge decisions", report["selected"], report["switched"], maxima)


if __name__ == "__main__":
    if not __debug__ or sys.version_info[:2] != (3, 9):
        raise RuntimeError("Use Python 3.9 with assertions enabled")
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=6)
    audit(parser.parse_args().workers)
