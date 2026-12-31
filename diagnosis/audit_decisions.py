"""Independent replay of the five residuals and three decisions, using only stripped logs."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import math
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "innovation"))
from independent import ROOT, emit, impulse, np, read, rows, sha, verify


HOME = ROOT / "outputs/log-diagnosis-04"
FIRST, STOP = 5, 595
N = STOP - FIRST
LABELS = ("normal", "bias", "delay", "load", "friction")
STAGES = ("normal",) + tuple(k + "_" + size for k in LABELS[1:] for size in ("small", "large"))
ONSET = np.arange(60, 391, 5)
WIDTH = np.arange(30, 121, 5)


@lru_cache(maxsize=1)
def transfer_bank():
    # Zero-pad to avoid circular convolution. The impulse uses independent ZOH
    # matrix exponentiation and a second-order scalar recurrence.
    return np.fft.rfft(np.array([impulse(j / 400.) for j in range(200, 721)]), n=1200)


def fit_mass(du, difference):
    transforms = transfer_bank() * np.fft.rfft(du, n=1200)
    position = np.fft.irfft(transforms, n=1200)[:, FIRST:STOP]
    costs = np.sum(np.square(position - difference), axis=1)
    assert np.isfinite(costs).all()
    return (int(costs.argmin()) + 200) / 400.


@lru_cache(maxsize=521)
def pulse_norms(mass):
    # Each requested onset shifts a zero-onset pulse, truncating its tail.
    # No leading sample is discarded because every onset is after FIRST.
    step = np.cumsum(impulse(mass))
    energy = []
    for width in WIDTH:
        pulse = step.copy()
        pulse[width:] -= step[:-width]
        energy.append(np.cumsum(pulse ** 2)[STOP - ONSET - 1])
    v = np.array(energy)
    assert np.min(v) > 0.
    return v


def load_residual(mass, residual):
    kernel = impulse(mass)
    # Cross-correlate once. The inner product with a pulse is the sum of
    # the inner products with its shifted input impulses.
    zero_padded = np.pad(residual, (FIRST, 600 - STOP))
    adjoint = np.correlate(zero_padded, kernel, mode="full")[599:]
    integral = np.r_[0., np.cumsum(adjoint)]
    dot = integral[WIDTH[:, None] + ONSET] - integral[ONSET]
    energy = pulse_norms(mass)
    alpha = np.clip(dot / energy, -4., 4.)
    reduction = alpha * (2. * dot - alpha * energy)
    wi, si = np.unravel_index(int(reduction.argmax()), reduction.shape)
    # Reconstruct the winning residual directly, avoiding SSE cancellation.
    u = np.zeros(600)
    u[ONSET[si]:ONSET[si] + WIDTH[wi]] = alpha[wi, si]
    return residual - np.convolve(u, kernel)[FIRST:STOP]


def ss(x):
    return float(x @ x)


def explain(ya, yb, du, d, mass):
    kernel = impulse(mass)
    anchor = ya[d + FIRST:d + STOP] + np.convolve(du, kernel)[FIRST:STOP]
    shifted = [yb[q + FIRST:q + STOP] - anchor for q in range(6)]
    r = shifted[d]
    offset = max(-.03, min(.03, math.fsum(r) / N))
    velocity = (yb[d + 1:d + STOP] - yb[d:d + STOP - 1]) * 50.
    h = np.convolve(velocity, kernel)[FIRST:STOP]
    friction = max(0., min(.6, -float(r @ h) / ss(h))) if ss(h) else 0.
    costs = [ss(r), ss(r - offset), min(ss(x) for q, x in enumerate(shifted) if q != d),
             ss(load_residual(mass, r)), ss(r + friction * h)]
    assert all(math.isfinite(v) and v >= 0. for v in costs)
    winner = min(range(1, 5), key=costs.__getitem__)
    gain = math.sqrt(max(0., costs[0] - costs[winner]) / .00005)
    best = LABELS[winner]
    return costs, gain, best, best if gain > 5. else "normal"


@lru_cache(maxsize=96)
def log(tag):
    path = HOME / "signals" / (tag + ".csv")
    with path.open(encoding="utf-8-sig") as f:
        assert f.readline().strip() == "time_s,reference,measurement,applied_input"
        x = np.loadtxt(f, delimiter=",")
    assert x.shape == (600, 4) and np.isfinite(x).all()
    assert np.max(np.abs(x[:, 0] - np.arange(600) / 50.)) < 1e-10
    assert np.array_equal(x[:, 1], np.r_[np.zeros(25), np.full(575, .5)])
    assert np.max(np.abs(x[:, 3])) <= 5.
    return x[:, 2], x[:, 3]


def check_one(row):
    where = row["index"], row["stage"]
    d, gate = int(row["declared"]), int(row["gate"])
    assert d in range(6) and gate in (0, 1), where
    ya, ua = log(row["source"])
    yb, ub = log(row["target"])
    du = ub - ua
    mass = fit_mass(du, yb[d + FIRST:d + STOP] - ya[d + FIRST:d + STOP])
    assert abs(float(row["mass"]) - mass) < 1e-12, (where, "mass", row["mass"], mass)
    costs, gain, best, profile = explain(ya, yb, du, d, mass)
    nominal = explain(ya, yb, du, d, 1.15)[-1]
    predictions = {"gated": best if gate else "normal", "profile": profile, "nominal": nominal}
    for name, value in predictions.items():
        assert row[name] == value, (where, name, row[name], value)
    expected = {name + "_mm": math.sqrt(v / N) * 1000. for name, v in zip(LABELS, costs)}
    expected["gain"] = gain
    errors = {k: abs(float(row[k]) - v) for k, v in expected.items()}
    for key, value in errors.items():
        assert value < 1e-7, (where, key, value, expected[key], row[key])
    return errors


def audit(workers):
    paths = ("frozen.json", "plan.json", "raw-check.json", "pairs.csv")
    files = {k: sha(HOME / k) for k in paths}
    verify(read(HOME / "frozen.json")["files"])
    raw = read(HOME / "raw-check.json")
    assert raw["passed"] and raw["runs"] == 2400
    for p in ("frozen.json", "plan.json"):
        assert files[p] == raw["files"][p]
    pairs = rows(HOME / "pairs.csv")
    assert len(pairs) == 2160
    assert {(int(r["index"]), r["stage"]) for r in pairs} == {
        (i, s) for i in range(240) for s in STAGES
    }
    sources = {}
    targets = set()
    for r in pairs:
        i = int(r["index"])
        assert r["truth"] == r["stage"].split("_")[0]
        assert sources.setdefault(i, r["source"]) == r["source"]
        targets.add(r["target"])
    ids = targets.union(sources.values())
    assert len(ids) == 2400
    for tag in ids:
        assert re.fullmatch("[0-9]{4}", tag)
        key = "signals/" + tag + ".csv"
        assert raw["files"][key] == sha(HOME / key), key
    maxima = {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for n, errors in enumerate(pool.map(check_one, pairs, chunksize=9), 1):
            for k, diff in errors.items():
                maxima[k] = max(maxima.get(k, 0.), diff)
            if n % 360 == 0:
                print("Verified", n, "/", len(pairs), flush=True)
    assert files == {k: sha(HOME / k) for k in paths}
    verify(read(HOME / "frozen.json")["files"])
    report = dict(passed=True, pairs=len(pairs), files=files, python=sys.version.split()[0],
                  max_abs=maxima, source_sha256=sha(Path(__file__)), grid_masses=521,
                  pulse_templates=len(ONSET) * len(WIDTH), decisions=len(pairs) * 3,
                  scope="Grid mass, five RMS residuals, improvement and three classifications. "
                        "The supplied compatibility gate is checked separately.")
    emit(HOME / "decision-check.json", report)
    print("Residual and gain differences", maxima, flush=True)


if __name__ == "__main__":
    if not __debug__ or sys.version_info[:2] != (3, 9):
        raise RuntimeError("Use the independent Python 3.9 interpreter with assertions enabled")
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=6)
    audit(parser.parse_args().workers)
