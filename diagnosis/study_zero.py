"""Freeze, run and unblind the sixth paired closed-loop log study."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import platform
import random

import study_weak as previous
from study import (CONFIG, HERE, KEEP, PRESETS, RAW, ROOT, check, config, controller_for, digest,
                   log_bytes, manifest, now, np, plant_for_config, read, rows, sha, write)
from zero import diagnose

OUT = ROOT / "outputs/log-zero-06"
PUBLIC05 = ROOT / "reports/log-weak-05/checks.json"
CUT = read(PUBLIC05)["thresholds"]
PRIOR = HERE / "observed-05.txt"
NOISE = ("white", "ar80")
STAGES = ("source", "normal", "bias", "drift", "load")
METHODS = ("single05", "selective05", "repeat24", "zero6", "zero24", "guard24")
ZERO_HEADER = ("time_s", "before_m", "after_m")


def history():
    earlier = previous.prior()
    earlier.update(dict.fromkeys(PRIOR.read_text().splitlines(), "log-weak-05"))
    assert len(earlier) == 18910
    known = previous.TEST / "observed.json"
    if known.exists():
        assert set(earlier) == set(read(known))
    return earlier


def freeze():
    paths = [CONFIG, PUBLIC05, PRIOR, previous.PRIOR, previous.ADD,
             ROOT / "docs/LOG_ZERO_06_PROTOCOL.md", ROOT / "docs/LOG_WEAK_05_PROTOCOL.md"]
    paths += list((ROOT / "src/controlstresslab").glob("*.py"))
    paths += [HERE / (k + ".py") for k in ("study_zero", "audit_zero", "zero", "study", "weak",
                                             "study_weak", "detector", "audit_weak", "audit_raw",
                                             "audit_decisions", "audit_plan")]
    paths += [ROOT / "innovation" / (k + ".py") for k in ("compatibility", "lab_io", "independent")]
    paths += [ROOT / "scripts" / (k + ".py") for k in
              ("check_compensation_evidence", "audit_preview_tenth_second", "audit_preview_convex")]
    data = dict(files=manifest(paths), prior=len(history()), cuts=CUT, presets=PRESETS, runs=4800,
                decisions=1920, stress=480, python=platform.python_version(), numpy=np.__version__)
    path = OUT / "frozen.json"
    if not path.exists():
        assert not OUT.exists()
        write(path, dict(utc=now(), **data), immutable=True)
    saved = read(path)
    if not all(saved[k] == val for k, val in data.items()):
        raise RuntimeError("Frozen study or dependencies changed")
    return sha(path)


def stimulus(row):
    data = previous.stimulus(row)
    if row["drift"]:
        data["sensor_drift_m"] = [row["drift"] * min(i, 599) / 599 for i in range(601)]
    return data


def design():
    frozen = freeze()
    old = history()
    rng = random.Random(441001)
    ids = list(range(4800))
    random.Random(441002).shuffle(ids)
    runs, labels, jobs, stationary = [], [], [], []
    for index in range(240):
        lag = index // 40
        mass = .5 + 1.3 * (index // 10 % 4 + rng.random()) / 4
        bounds = ((-2., -1.), (-1., -.15), None, (.15, 1.), (1., 2.))[index // 2 % 5]
        a = rng.uniform(*bounds) if bounds else 0.
        start, width = rng.randint(60, 390), rng.randint(30, 120)
        sign = 1 if index % 2 == 0 else -1
        for regime in NOISE:
            tags = {}
            for rep in range(2):
                for state in STAGES:
                    tag = "%04d" % ids[len(runs)]
                    tags[rep, state] = tag
                    change = .02 * (-1 if a > 0 else 1 if a < 0 else sign) if state == "load" else 0.
                    source = state == "source"
                    r = dict(id=tag, index=index, noise=regime, rep=rep, stage=state,
                             method="PID_aw" if source else "PI", mass=mass, delay=lag, damping=.6,
                             amplitude=a + change, start=start, width=width,
                             bias=.002 * sign if state == "bias" else 0.,
                             drift=.004 * sign if state == "drift" else 0.,
                             seed=(442000 if source else 443000) + 2 * index + rep)
                    h = digest(stimulus(r))
                    if h in old:
                        raise ValueError("Overlapping dynamic input " + tag)
                    old[h] = "log-zero-06/" + tag
                    runs.append(dict(**r, input_sha256=h))
                    if not rep and not source:
                        stationary.append(dict(id=tag, noise=regime, start_seed=444000 + index,
                                               end_seed=445000 + index, first=r["bias"],
                                               last=r["bias"] + r["drift"]))
            for state in (*STAGES[1:], "fixture"):
                target = "normal" if state == "fixture" else state
                zero = "bias" if state == "fixture" else state
                job = dict(a=tags[0, "source"], b=tags[0, target], a2=tags[1, "source"],
                           b2=tags[1, target], z=tags[0, zero], delay=lag)
                labels.append(dict(index=index, noise=regime, truth=target,
                                   stress=int(state == "fixture"), sign=sign, **job))
                jobs.append(job)
    random.Random(441003).shuffle(jobs)
    assert len(runs) == 4800 and len(old) == 23710 and len(jobs) == 2400 and len(stationary) == 1920
    write(OUT / "plan.json", dict(frozen=frozen, runs=runs, static=stationary, prior=18910, overlap=0), True)
    for name, data in (("jobs", jobs), ("labels", labels), ("observed", old)):
        write(OUT / (name + ".json"), data, True)
    return runs, stationary, jobs


def run_dynamic(row):
    if not row["drift"]:
        return previous.simulate((OUT, row))
    data = stimulus(row)
    assert digest(data) == row["input_sha256"] and row["method"] == "PI"
    plant = plant_for_config(config(row))
    ctl = controller_for(row["method"], PRESETS[row["method"]])
    plant.reset()
    ctl.reset()
    lag = row["delay"]
    if hasattr(ctl, "configure_sampling"):
        ctl.configure_sampling(.02, lag * .02)
    samples, raw = [], []
    for k in range(600):
        ref, force = data["reference"][k], data["disturbance"][k]
        y = float(plant.output)
        samples.append(y + data["noise"][k] + data["sensor_drift_m"][k])
        z = samples[k - lag] if k >= lag else 0.
        request = float(ctl.command(ref, z, .02))
        u = min(5., max(-5., request))
        ctl.observe_applied(u)
        raw.append((k / 50, ref, y, z, request, u, force))
        plant.advance(u, force, .02)
    assert np.isfinite(raw).all() and max(abs(v[2]) for v in raw) < 20
    paths = []
    for name, cols in (("raw", range(7)), ("signals", KEEP)):
        path = OUT / name / (row["id"] + ".csv")
        body = log_bytes([RAW[j] for j in cols], [[v[j] for j in cols] for v in raw])
        if not path.exists():
            with path.open("xb") as f:
                f.write(body)
        assert path.read_bytes() == body
        paths.append(path)
    return manifest(paths)


def run_static(row):
    def readings(seed, level):
        rng = random.Random(seed)
        noise = [rng.gauss(0., .005) for _ in range(600)]
        if row["noise"] == "ar80":
            for k in range(1, 600):
                noise[k] = .8 * noise[k - 1] + .6 * noise[k]
        return [x + level for x in noise]
    p = readings(row["start_seed"], row["first"])
    q = readings(row["end_seed"], row["last"])
    path = OUT / "static" / (row["id"] + ".csv")
    body = log_bytes(ZERO_HEADER, [(i/50, p[i], q[i]) for i in range(600)])
    if not path.exists():
        with path.open("xb") as f:
            f.write(body)
    assert path.read_bytes() == body
    return manifest([path])


@lru_cache(maxsize=256)
def zero_log(tag):
    z = np.loadtxt(OUT / "static" / (tag + ".csv"), delimiter=",", skiprows=1)
    assert z.shape == (600, 3) and np.array_equal(z[:, 0], np.arange(600)/50)
    return z[:, 1:]


def predict(job):
    a, b, a2, b2 = (previous.load(OUT, job[k]) for k in ("a", "b", "a2", "b2"))
    return {**job, **diagnose(a, b, a2, b2, job["delay"], zero_log(job["z"]), CUT)}


def compute(workers):
    lock = freeze()
    runs, stationary, jobs = design()
    for name in ("raw", "signals", "static"):
        (OUT / name).mkdir(exist_ok=True)
    files = manifest([OUT / f for f in ("plan.json", "jobs.json", "labels.json", "observed.json")])
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for task, data in ((run_dynamic, runs), (run_static, stationary)):
            for i, hashes in enumerate(pool.map(task, data, chunksize=8), 1):
                files.update(hashes)
                if i % 960 == 0:
                    print(task.__name__, i, "/", len(data), flush=True)
        assert len(files) == 11524
        write(OUT / "runs.json", dict(n=len(runs), static=len(stationary), files=files), True)
        answers = []
        for i, prediction in enumerate(pool.map(predict, jobs, chunksize=6), 1):
            answers.append(prediction)
            if i % 480 == 0:
                print("predictions", i, flush=True)
    check(files)
    assert freeze() == lock and len(answers) == 2400
    path = OUT / "decisions.json"
    data = dict(frozen=lock, simulations=sha(OUT / "runs.json"), results=answers)
    if not path.exists():
        write(path, dict(sealed=now(), **data), True)
    else:
        saved = read(path)
        assert all(saved[k] == v for k, v in data.items())
    print("sealed", sha(path))


def group(data, method):
    misses = sum(r["truth"] != "normal" and r[method] == "normal" for r in data)
    fp = sum(r["truth"] == "normal" and r[method] != "normal" for r in data)
    correct = sum(r[method] == r["truth"] for r in data)
    sensor = sum(r["truth"] in ("bias", "drift") and r[method] in ("bias", "drift") for r in data)
    time = dict(single05=0, selective05=24, repeat24=24, zero6=6, zero24=24, guard24=24)[method]
    count = sum(r["repeat05"] for r in data) if method == "selective05" else len(data)
    return dict(n=len(data), correct=correct, false_alarm=fp, miss=misses,
                wrong=len(data)-correct-fp-misses, sensor=sensor, extra_seconds=count * time)


def score():
    sealed = read(OUT / "decisions.json")
    assert sealed["frozen"] == freeze() and sealed["simulations"] == sha(OUT / "runs.json")
    check(read(OUT / "runs.json")["files"])
    table = {(r["b"], r["z"]): r for r in sealed["results"]}
    primary, stress = [], []
    for label in read(OUT / "labels.json"):
        pred = table.pop((label["b"], label["z"]))
        assert all(v == label[k] for k, v in pred.items() if k in label)
        (stress if label["stress"] else primary).append({**label, **pred})
    assert not table and len(primary) == 1920 and len(stress) == 480
    groups = []
    for noise in (*NOISE, "both"):
        for state in (*STAGES[1:], "all", "fixture"):
            subset = [r for r in (stress if state == "fixture" else primary)
                      if noise in (r["noise"], "both") and state in ("all", "fixture", r["truth"])]
            for method in METHODS:
                groups.append(dict(noise=noise, state=state, method=method, **group(subset, method)))
    matched = [r for r in primary if r["noise"] == "ar80" and r["truth"] == "bias"]
    diff = np.array([int(r["zero24"] == "bias") - int(r["repeat24"] == "bias") for r in matched])
    samples = np.random.default_rng(446000).choice(diff, (10000, 240)).mean(axis=1)
    limits = (np.percentile(samples, [2.5, 97.5]) * 100).tolist()
    fp = {v["noise"]: v["false_alarm"] for v in groups if v["state"] == "normal" and
          v["method"] == "zero24" and v["noise"] != "both"}
    offsets = []
    for regime in NOISE:
        for truth in STAGES[1:]:
            subset = [r for r in primary if r["noise"] == regime and r["truth"] == truth]
            for method in ("zero6", "zero24", "guard24"):
                delta = [abs(r[method + "_mid_mm"] - (2 * r["sign"] if truth in ("bias","drift") else 0))
                         for r in subset]
                offsets.append(dict(noise=regime, truth=truth, method=method, n=len(delta),
                                    mean_mm=float(np.mean(delta)), median_mm=float(np.median(delta)),
                                    p95_mm=float(np.percentile(delta, 95)), max_mm=float(max(delta))))
    errors = [r for r in primary if r["zero24"] != r["truth"]]
    exports = {"pairs": primary, "fixture": stress, "groups": groups, "offsets": offsets}
    if errors:
        exports["errors"] = errors
    for name, data in exports.items():
        previous.preserve(OUT / (name + ".csv"), data)
    files = manifest([OUT / (k + ".csv") for k in exports] + [OUT / "decisions.json", OUT / "runs.json"])
    result = dict(files=files, fixed=int(sum(diff == 1)), worse=int(sum(diff == -1)),
                  difference=int(diff.sum()), interval_pp=limits, false_alarms=fp, errors=len(errors),
                  supported=bool(diff.sum() > 0 and max(fp.values()) <= 4))
    write(OUT / "summary.json", result, True)
    print({k: v for k, v in result.items() if k != "files"})


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    cli = argparse.ArgumentParser()
    cli.add_argument("stage", choices=("freeze", "compute", "score"))
    cli.add_argument("--workers", type=int, choices=range(1, 9), default=6)
    args = cli.parse_args()
    if args.stage == "freeze":
        print(freeze())
    elif args.stage == "compute":
        compute(args.workers)
    else:
        score()
