"""Preregistered 05 study. Generate the test set only after locking calibration."""
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import argparse
import platform
import random

from study import (CONFIG, HERE, KEEP, PRESETS, PRIOR, RAW, ROOT, check, config, controller_for,
                   digest, log_bytes, manifest, now, np, payload, plant_for_config, read,
                   sha, write)
from weak import average_pair, compare, estimate

OUT = ROOT / "outputs/log-weak-05"
CAL, TEST = OUT / "calibration", OUT / "validation"
LOCK = OUT / "thresholds.json"
OLDER = ROOT / "outputs/log-diagnosis-04c/observed-after-transfer.json"
ADD = HERE / "observed-04.txt"
NOISE = ("white", "ar80")
METHODS = ("legacy", "raw", "single", "selective", "all_negative")
STAGES = ("source", "normal", "bias", "load")


def prior():
    seen = set(PRIOR.read_text().splitlines()) | set(ADD.read_text().splitlines())
    assert len(seen) == 13150
    if OLDER.exists():
        assert seen == set(read(OLDER))
    return dict.fromkeys(sorted(seen), "before 05")


def freeze():
    paths = [CONFIG, PRIOR, ADD, ROOT / "docs/LOG_WEAK_05_PROTOCOL.md",
             ROOT / "docs/LOG_DIAGNOSIS_04_PROTOCOL.md"]
    paths += list((ROOT / "src/controlstresslab").glob("*.py"))
    paths += [HERE / (f + ".py") for f in ("study", "detector", "weak", "study_weak", "audit_weak",
                                              "audit_raw", "audit_plan", "audit_decisions")]
    paths += [ROOT / "innovation" / (f + ".py") for f in ("lab_io", "compatibility", "independent")]
    paths += [ROOT / "scripts" / (f + ".py") for f in ("audit_preview_convex", "audit_preview_tenth_second",
                                                         "check_compensation_evidence")]
    path = OUT / "frozen.json"
    info = dict(files=manifest(paths), prior=len(prior()), runs=5760, presets=PRESETS,
                python=platform.python_version(), numpy=np.__version__)
    if not path.exists():
        assert not OUT.exists()
        write(path, dict(utc=now(), **info), immutable=True)
    saved = read(path)
    assert all(saved[k] == val for k, val in info.items())
    return sha(path)


def stimulus(row):
    data = payload(row)
    if row["noise"] == "ar80":
        seq = list(data["noise"])
        for k in range(1, len(seq)):
            seq[k] = .8 * seq[k - 1] + .6 * seq[k]
        data["noise"] = seq
    return data


def locked_cut():
    saved = read(LOCK)
    check(saved["files"])
    assert saved["freeze"] == freeze()
    return saved["thresholds"]


def design(folder):
    frozen = freeze()
    cal = folder == CAL
    base, count = (421000, 1920) if cal else (431000, 3840)
    if not cal:
        locked_cut()
    seen = prior() if cal else read(CAL / "observed.json")
    assert len(seen) == (13150 if cal else 15070)
    old = len(seen)
    rng = random.Random(base + 1)
    ids = list(range(count))
    random.Random(base + 2).shuffle(ids)
    runs, jobs, labels = [], [], []
    for i in range(240):
        lag = i // 40
        m = .5 + 1.3 * (i // 10 % 4 + rng.random()) / 4
        bounds = ((-2., -1.), (-1., -.15), None, (.15, 1.), (1., 2.))[i // 2 % 5]
        a = rng.uniform(*bounds) if bounds else 0.
        t, w = rng.randint(60, 390), rng.randint(30, 120)
        sign = 1 if i % 2 == 0 else -1
        for noise in NOISE:
            tags = {}
            for rep in range(2):
                for j, stage in enumerate(STAGES[:2] if cal else STAGES):
                    tag = "%04d" % ids[len(runs)]
                    tags[rep, j] = tag
                    change = .02 * (-1 if a > 0 else 1 if a < 0 else sign) if j == 3 else 0.
                    row = dict(id=tag, index=i, noise=noise, rep=rep, stage=stage,
                               method="PI" if j else "PID_aw", mass=m, delay=lag,
                               amplitude=a + change, start=t, width=w, bias=.002 * sign if j == 2 else 0.,
                               damping=.6, seed=base + (2000 if j else 1000) + 2 * i + rep)
                    h = digest(stimulus(row))
                    if h in seen:
                        raise ValueError("Duplicate input " + tag)
                    seen[h] = folder.name + "/" + tag
                    runs.append(dict(**row, input_sha256=h))
            for j in range(1, 2 if cal else 4):
                job = dict(a=tags[0, 0], b=tags[0, j], a2=tags[1, 0], b2=tags[1, j], delay=lag)
                jobs.append(job)
                labels.append(dict(index=i, noise=noise, truth=STAGES[j], **job))
    assert len(runs) == count and len(jobs) == (480 if cal else 1440)
    random.Random(base + 3).shuffle(jobs)
    write(folder / "plan.json", dict(frozen=frozen, lock=None if cal else sha(LOCK),
                                     runs=runs, prior=old, overlap=0), True)
    for name, data in (("jobs", jobs), ("labels", labels), ("observed", seen)):
        write(folder / (name + ".json"), data, True)
    return runs, jobs


def simulate(task):
    folder, row = task
    plant = plant_for_config(config(row))
    ctl = controller_for(row["method"], PRESETS[row["method"]])
    plant.reset()
    ctl.reset()
    lag = row["delay"]
    if hasattr(ctl, "configure_sampling"):
        ctl.configure_sampling(.02, lag * .02)
    data = stimulus(row)
    assert digest(data) == row["input_sha256"]
    samples, raw = [], []
    for k in range(600):
        ref, force = data["reference"][k], data["disturbance"][k]
        y = float(plant.output)
        samples.append(y + data["noise"][k] + row["bias"])
        z = samples[k - lag] if k >= lag else 0.
        request = float(ctl.command(ref, z, .02))
        u = min(5., max(-5., request))
        ctl.observe_applied(u)
        raw.append((k / 50, ref, y, z, request, u, force))
        plant.advance(u, force, .02)
    assert np.isfinite(raw).all() and max(abs(v[2]) for v in raw) < 20
    hashes = {}
    for name, columns in (("raw", range(7)), ("signals", KEEP)):
        path = folder / name / (row["id"] + ".csv")
        body = log_bytes([RAW[j] for j in columns], [[v[j] for j in columns] for v in raw])
        if path.exists():
            assert path.read_bytes() == body
        else:
            with path.open("xb") as f:
                f.write(body)
        hashes.update(manifest([path]))
    return hashes


@lru_cache(maxsize=512)
def load(folder, tag):
    return np.loadtxt(folder / "signals" / (tag + ".csv"), delimiter=",", skiprows=1)


def predict(task):
    folder, job, cut = task
    a, b = load(folder, job["a"]), load(folder, job["b"])
    first = estimate(a, b, job["delay"])
    pooled = average_pair(a, b, load(folder, job["a2"]), load(folder, job["b2"]), job["delay"])
    record = dict(**job, **first, **{name + "2": v for name, v in pooled.items()})
    if cut:
        record.update(compare(first, pooled, cut))
    return record


def compute(folder, workers):
    frozen = freeze()
    runs, jobs = design(folder)
    cut = None if folder == CAL else locked_cut()
    for name in ("signals", "raw"):
        (folder / name).mkdir(exist_ok=True)
    files = manifest([folder / f for f in ("plan.json", "jobs.json", "labels.json", "observed.json")])
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for i, hashes in enumerate(pool.map(simulate, [(folder, row) for row in runs], chunksize=8), 1):
            files.update(hashes)
            if i % 480 == 0:
                print(folder.name, "simulated", i, "/", len(runs), flush=True)
        assert len(files) == 2 * len(runs) + 4
        write(folder / "runs.json", dict(n=len(runs), files=files), True)
        results = list(pool.map(predict, [(folder, job, cut) for job in jobs], chunksize=6))
    check(files)
    assert freeze() == frozen and len(results) == len(jobs)
    path = folder / "decisions.json"
    data = dict(cut=cut, freeze=frozen, simulations=sha(folder / "runs.json"), results=results)
    if not path.exists():
        write(path, dict(sealed=now(), **data), True)
    else:
        saved = read(path)
        assert all(saved[k] == v for k, v in data.items())
    print(folder.name, "sealed", len(results), "decisions", flush=True)


def merge(folder):
    data = read(folder / "decisions.json")
    assert data["freeze"] == freeze() and data["simulations"] == sha(folder / "runs.json")
    check(read(folder / "runs.json")["files"])
    if folder == TEST:
        assert data["cut"] == locked_cut()
    outputs = {r["b"]: r for r in data["results"]}
    labels = read(folder / "labels.json")
    assert len(outputs) == len(labels) == len(data["results"])
    merged = []
    for label in labels:
        row = outputs.pop(label["b"])
        assert all(row[k] == v for k, v in label.items() if k in row)
        merged.append({**label, **row})
    assert not outputs
    return merged


def preserve(path, rows):
    data = log_bytes(list(rows[0]), [list(r.values()) for r in rows])
    if not path.exists():
        with path.open("xb") as f:
            f.write(data)
    assert path.read_bytes() == data


def calibrate():
    rows = merge(CAL)
    assert len(rows) == 480 and all(r["truth"] == "normal" for r in rows)
    stats = {}
    for noise in NOISE:
        group = [r for r in rows if r["noise"] == noise]
        assert len(group) == 240
        stats[noise] = dict(A=sorted(r["gain"] for r in group)[-2],
                            U=sorted(max(r["score"], r["score2"]) for r in group)[-2],
                            L=sorted(r["score"] for r in group)[143])
    cut = {k: max(v[k] for v in stats.values()) for k in ("A", "U", "L")}
    assert 0 < cut["L"] < cut["U"]
    preserve(CAL / "pairs.csv", rows)
    files = manifest([CAL / name for name in ("pairs.csv", "decisions.json", "observed.json", "runs.json")])
    body = dict(freeze=freeze(), stats=stats, thresholds=cut, files=files)
    if not LOCK.exists():
        write(LOCK, dict(sealed=now(), **body), True)
    assert locked_cut() == cut
    print("calibrated and locked", cut, sha(LOCK), flush=True)


def counts(records, method):
    negative = sum(r["single"] == "normal" for r in records)
    repeats = sum(r["repeat"] for r in records) if method == "selective" else (
        negative if method == "all_negative" else 0)
    errors = [r for r in records if r[method] != r["truth"]]
    return dict(correct=len(records) - len(errors), false_alarm=sum(r["truth"] == "normal" for r in errors),
                miss=sum(r[method] == "normal" for r in errors),
                wrong_cause=sum(r[method] != "normal" and r["truth"] != "normal" for r in errors),
                repeats=repeats)


def score():
    rows = merge(TEST)
    assert len(rows) == 1440
    preserve(TEST / "pairs.csv", rows)
    eligible = sum(r["single"] == "normal" for r in rows)
    repeats = sum(r["repeat"] for r in rows)
    p = repeats / eligible if eligible else 0.
    groups = []
    for noise in (*NOISE, "both"):
        for truth in ("normal", "bias", "load", "weak", "all"):
            records = [r for r in rows if (noise in (r["noise"], "both")) and
                       (truth in (r["truth"], "all") or (truth == "weak" and r["truth"] != "normal"))]
            values = {m: counts(records, m) for m in METHODS}
            one, full = values["single"], values["all_negative"]
            values["uniform_expected"] = {k: one[k] + p * (full[k] - one[k]) for k in one}
            for method, result in values.items():
                groups.append(dict(noise=noise, truth=truth, method=method, n=len(records), **result))
    preserve(TEST / "groups.csv", groups)
    errors = [r for r in rows if r["selective"] != r["truth"]]
    if errors:
        preserve(TEST / "errors.csv", errors)
    def group(noise, truth, method):
        return next(v for v in groups if (v["noise"], v["truth"], v["method"]) == (noise, truth, method))
    false = {m: {z: group(z, "normal", m)["false_alarm"] for z in NOISE} for m in METHODS}
    delta = (group("both", "weak", "selective")["correct"]
             - group("both", "weak", "uniform_expected")["correct"])
    supported = max(false["selective"].values()) <= 4 and repeats <= 720 and delta > 0
    files = manifest([TEST / f for f in ("decisions.json", "pairs.csv", "groups.csv", "runs.json")] +
                     [LOCK] + ([TEST / "errors.csv"] if errors else []))
    result = dict(files=files, false_alarms=false, eligible=eligible, repeats=repeats, p=p,
                  advantage=delta, selective_errors=len(errors), supported=supported)
    write(OUT / "summary.json", result, True)
    print(result)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    cli = argparse.ArgumentParser()
    cli.add_argument("stage", choices=["freeze", "calibrate", "validate", "score"])
    cli.add_argument("--workers", type=int, default=6)
    args = cli.parse_args()
    if args.stage == "freeze":
        print(freeze())
    elif args.stage == "calibrate":
        compute(CAL, args.workers)
        calibrate()
    elif args.stage == "validate":
        compute(TEST, args.workers)
    else:
        score()
