"""Independent reconstruction of the 04 design, stimuli and blinded pair mapping."""
from collections import Counter
import csv
import hashlib
from itertools import product
import json
from pathlib import Path
import random
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT / "outputs/log-diagnosis-04"
BEFORE = ROOT / "diagnosis/observed-before.txt"
OLD = ROOT / "outputs/log-compatibility-03/observed-after-compatibility.json"
AFTER = "observed-after-diagnosis.json"
FIRST_LOCK = "3625532e74bbae10e1852c9b9d29fe6fb3b48c5f44b881577ba854a6972d85e3"
STRATA = ((-2., -1.), (-1., -.15), None, (.15, 1.), (1., 2.))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def unique_object(fields):
    value = dict(fields)
    assert len(value) == len(fields), "Duplicate JSON keys"
    return value


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_object)


def fingerprint(run):
    # Canonical numeric inputs are all binary64. IDs and labels are deliberately absent.
    rng = random.Random(run["seed"])
    start, width = run["start"], run["width"]
    signal = [0.] * 601
    signal[start:start+width] = [run["amplitude"]] * width
    payload = dict(
        model="second_order",
        plant=dict(mass_kg=run["mass"], stiffness_N_m=4., damping_N_s_m=run["damping"],
                   initial_output=0., initial_velocity_m_s=0.),
        dt_s=.02, duration_s=12., input_limit=5., measurement_delay_s=run["delay"] / 50.,
        reference=[0.] * 25 + [.5] * 576, disturbance=signal,
        noise=[rng.gauss(0., .005) for _ in range(601)],
    )
    if run["bias"] != 0:
        payload["sensor_bias_m"] = run["bias"]
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def scenarios():
    rng = random.Random(391101)
    ids = [f"{i:04d}" for i in range(2400)]
    random.Random(391102).shuffle(ids)
    strata = product(range(6), range(4), STRATA, (1, -1))
    for i, (declared, band, bounds, sign) in enumerate(strata):
        mass = .5 + 1.3 * (band + rng.random()) / 4.
        amplitude = rng.uniform(*bounds) if bounds else 0.
        start, width = rng.randrange(60, 391), rng.randrange(30, 121)
        direction = 1 if declared < 3 else -1
        polarity = -1 if amplitude > 0 else 1 if amplitude < 0 else sign
        changes = (
            ("source", dict(method="PID_aw", seed=392001 + i)),
            ("normal", {}),
            ("bias_small", dict(bias=.002 * sign)),
            ("bias_large", dict(bias=.010 * sign)),
            ("delay_small", dict(delay=declared + direction)),
            ("delay_large", dict(delay=declared + 2 * direction)),
            ("load_small", dict(amplitude=amplitude + .02 * polarity)),
            ("load_large", dict(amplitude=amplitude + .10 * polarity)),
            ("friction_small", dict(damping=.65)),
            ("friction_large", dict(damping=.80)),
        )
        for j, (stage, change) in enumerate(changes):
            run = dict(id=ids[10*i+j], index=i, stage=stage, method="PI", mass=mass,
                       delay=declared, declared=declared, amplitude=amplitude,
                       start=start, width=width, seed=393001+i, bias=0., damping=.6)
            run.update(change)
            assert 0 <= run["delay"] <= 5 and abs(run["amplitude"]) <= 2
            run["input_sha256"] = fingerprint(run)
            yield run


def prior():
    keys = BEFORE.read_text(encoding="ascii").splitlines()
    assert keys == sorted(set(keys)) and len(keys) == 8830
    assert all(re.fullmatch("[0-9a-f]{64}", k) for k in keys)
    if OLD.exists():
        audit = read(OLD.with_name("independent-check.json"))
        assert audit["passed"] and sha(OLD) == audit["files"][OLD.name]
        assert set(read(OLD)) == set(keys)
    return set(keys)


def attempts(plan, jobs, labels):
    checked = {}
    for number in ("01", "02"):
        folder = HOME.with_name(HOME.name + "-attempt-" + number)
        if not folder.is_dir():
            continue
        lock = sha(folder / "frozen.json")
        assert not (folder / "decisions.json").exists()
        if number == "01":
            assert lock == FIRST_LOCK
            earlier = read(folder / "plan.json")
            assert earlier["frozen_sha256"] == lock
            assert earlier["runs"] == plan["runs"]
            assert read(folder / "jobs.json") == jobs and read(folder / "key.json") == labels
            assert set(read(folder / AFTER)) == set(read(HOME / AFTER))
            checked[number] = dict(frozen_sha256=lock, same_runs=2400, same_jobs=2160,
                                   same_labels=2160, decisions_present=False)
        else:
            assert not any((folder / f).exists() for f in ("plan.json", "jobs.json", "key.json"))
            checked[number] = dict(frozen_sha256=lock, plan_created=False, decisions_present=False)
    return checked


def audit():
    names = ("frozen.json", "plan.json", "jobs.json", "key.json", AFTER,
             "simulations.json", "decisions.json", "pairs.csv")
    files = {name: sha(HOME / name) for name in names}
    frozen = read(HOME / "frozen.json")
    plan = read(HOME / "plan.json")
    assert files["frozen.json"] == plan["frozen_sha256"]
    assert frozen["prior"] == plan["prior"] == 8830 and plan["overlap"] == 0
    assert len(plan["runs"]) == frozen["runs"] == 2400 and frozen["pairs"] == 2160
    for name in ("docs/LOG_DIAGNOSIS_04_PROTOCOL.md", "diagnosis/observed-before.txt"):
        assert sha(ROOT / name) == frozen["files"][name]
    previous = prior()
    observed = read(HOME / AFTER)
    if OLD.exists():
        assert all(observed[k] == v for k, v in read(OLD).items())
    new = {}
    jobs = []
    labels = []
    source = {}
    for row_number, expected in enumerate(scenarios()):
        run = plan["runs"][row_number]
        if run != expected:
            keys = set(run) | set(expected)
            fields = sorted(k for k in keys if run.get(k) != expected.get(k))
            raise AssertionError((row_number, expected["stage"], fields))
        assert all(type(run[k]) is type(v) for k, v in expected.items()), row_number
        i, stage, h = run["index"], run["stage"], run["input_sha256"]
        assert h not in previous and h not in new, (i, stage, "duplicate stimulus")
        new[h] = run["id"]
        assert observed[h] == HOME.name + "/" + run["id"]
        if stage == "source":
            source[i] = run["id"]
        else:
            job = dict(source=source[i], target=run["id"], declared=run["declared"])
            jobs.append(job)
            labels.append(dict(index=i, stage=stage, truth=stage.partition("_")[0], **job))
    assert len(source) == 240 and len(set(new.values())) == len(new) == 2400
    assert len(observed) == 11230 and set(observed) == previous.union(new)
    assert len(jobs) == 2160 and labels == read(HOME / "key.json")
    random.Random(391103).shuffle(jobs)
    assert jobs == read(HOME / "jobs.json")
    attempts_checked = attempts(plan, jobs, labels)

    # Check that the sealed predictions are in blinded job order and each
    # unblinded CSV entry is the corresponding exact prediction plus its label.
    simulations = read(HOME / "simulations.json")
    assert simulations["runs"] == 2400
    for name in ("frozen.json", "plan.json", "jobs.json", "key.json", AFTER):
        key = (HOME / name).relative_to(ROOT).as_posix()
        assert simulations["files"][key] == files[name]
    sealed = read(HOME / "decisions.json")
    assert sealed["frozen_sha256"] == files["frozen.json"]
    assert sealed["simulation_sha256"] == files["simulations.json"]
    predictions = sealed["records"]
    assert len(predictions) == len(jobs)
    for job, decision in zip(jobs, predictions):
        assert all(job[k] == decision[k] for k in job)
        assert not {"index", "stage", "truth"}.intersection(decision)
    by_target = {p["target"]: p for p in predictions}
    assert len(by_target) == 2160
    with (HOME / "pairs.csv").open(encoding="utf-8-sig", newline="") as stream:
        scored = list(csv.DictReader(stream))
    assert len(scored) == len(labels)
    for label, row in zip(labels, scored):
        expected = dict(label, **by_target[label["target"]])
        assert row == {k: str(v) for k, v in expected.items()}, label["target"]

    assert files == {k: sha(HOME / k) for k in names}
    result = dict(passed=True, runs=len(new), cases=len(source), pairs=len(jobs),
                  previous=len(previous), observed=len(observed), overlap=0, duplicates=0,
                  verified_fingerprints=len(new), values_per_sequence=601,
                  targets_by_class=dict(Counter(item["truth"] for item in labels)),
                  attempts=attempts_checked, python=sys.version.split()[0],
                  source_sha256=sha(Path(__file__)), files=files)
    target = HOME / "plan-check.json"
    if target.exists():
        assert read(target) == result, "Preserving different existing plan audit"
    else:
        with target.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, indent=2, allow_nan=False)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    if not __debug__ or sys.version_info[:2] != (3, 9):
        raise RuntimeError("Use the independent Python 3.9 interpreter with assertions enabled")
    audit()
