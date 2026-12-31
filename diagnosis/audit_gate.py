"""Independent replay of the 04 binary consistency gate, using only declared inputs."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import math
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "innovation"))
from independent import ROOT, emit, impulse, np, read, rows, sha, verify

HOME = ROOT / "outputs/log-diagnosis-04"
MASS = np.arange(200, 721) / 400.
# Inverse squared peak acceleration gain for the nominal damping and stiffness.
FACTOR = (.6**2 / 4) * (MASS - .6**2 / 16)
PAD = (.0025 / 2)**2 * math.sqrt(.02 / 4.8) / np.sqrt(FACTOR[:-1] * FACTOR[1:])


@lru_cache(maxsize=1)
def spectra():
    # independent.impulse uses the matrix exponential followed by a scalar
    # recurrence. Its damping is always 0.6, including for friction injections.
    return np.fft.rfft(np.array([impulse(m) for m in MASS]), n=1200)


@lru_cache(maxsize=64)
def signal(tag):
    path = HOME / "signals" / (tag + ".csv")
    with path.open(encoding="utf-8-sig") as stream:
        assert stream.readline().strip() == "time_s,reference,measurement,applied_input", tag
        data = np.loadtxt(stream, delimiter=",")
    assert data.shape == (600, 4) and np.isfinite(data).all(), tag
    assert np.max(np.abs(data[:, 0] - np.arange(600) / 50)) < 1e-10, tag
    assert np.array_equal(data[:, 1], np.r_[np.zeros(25), np.full(575, .5)]), tag
    assert np.max(np.abs(data[:, 3])) <= 5., tag
    return data


def feasible_segments(task):
    source, target, declared = task
    x, y = signal(source), signal(target)
    assert np.array_equal(x[:, :2], y[:, :2])
    dy, du = (y[:, 2:] - x[:, 2:]).T
    # Linear convolution, with enough zero padding to preclude time wrapping.
    position = np.fft.irfft(spectra() * np.fft.rfft(du, n=1200), n=1200)
    residual = dy[60:] - position[:, 60-declared:600-declared]
    assert residual.shape == (521, 540) and np.isfinite(residual).all()
    margin = PAD * np.linalg.norm(du)
    lower, upper = np.zeros(520), np.ones(520)
    blocks = 0
    for width in (90, 30, 10):
        tol = .005 * math.sqrt(2. / width) * 4. + 1e-9 + margin
        for start in range(0, 540, width):
            means = residual[:, start:start+width].mean(axis=1)
            # Each strip is two linear inequalities a*t <= b for one shared
            # interpolation fraction t. Intersect them one block at a time.
            for sign in (-1., 1.):
                a = sign * np.diff(means)
                b = tol - sign * means[:-1]
                lower[(a == 0) & (b < 0)] = 2.
                pos, neg = a > 0, a < 0
                upper[pos] = np.minimum(upper[pos], b[pos] / a[pos])
                lower[neg] = np.maximum(lower[neg], b[neg] / a[neg])
            blocks += 1
    assert blocks == 78
    return int(np.count_nonzero(lower <= upper))


def audit(workers):
    files = {name: sha(HOME / name) for name in ("frozen.json", "plan.json", "raw-check.json", "pairs.csv")}
    verify(read(HOME / "frozen.json")["files"])
    raw = read(HOME / "raw-check.json")
    assert raw["passed"] and raw["runs"] == 2400
    for key in ("frozen.json", "plan.json"):
        assert raw["files"][key] == files[key]
    pairs = rows(HOME / "pairs.csv")
    assert len(pairs) == 2160
    tasks = []
    source_by_case = {}
    targets = set()
    for row in pairs:
        i, d = int(row["index"]), int(row["declared"])
        assert i in range(240) and d in range(6) and int(row["gate"]) in (0, 1)
        src, tgt = row["source"], row["target"]
        assert source_by_case.setdefault(i, (src, d)) == (src, d)
        targets.add(tgt)
        tasks.append((src, tgt, d))
    assert len(source_by_case) == 240 and len(targets) == 2160
    ids = targets.union(s for s, _ in source_by_case.values())
    assert len(ids) == 2400
    for tag in ids:
        assert re.fullmatch(r"[0-9]{4}", tag)
        key = "signals/" + tag + ".csv"
        assert raw["files"][key] == sha(HOME / key), key
    conflicts = 0
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for n, count in enumerate(pool.map(feasible_segments, tasks, chunksize=9), 1):
            row = pairs[n-1]
            gate = int(count == 0)
            assert gate == int(row["gate"]), (row["index"], row["target"], gate, row["gate"], count)
            conflicts += gate
            if n % 360 == 0:
                print("Checked gates", n, "/", len(pairs), flush=True)
    verify(read(HOME / "frozen.json")["files"])
    assert files == {k: sha(HOME / k) for k in files}
    for tag in ids:
        key = "signals/" + tag + ".csv"
        assert raw["files"][key] == sha(HOME / key), key
    report = dict(passed=True, pairs=len(pairs), conflicts=conflicts, files=files,
                  source_sha256=sha(Path(__file__)), python=sys.version.split()[0],
                  grid_masses=len(MASS), blocks_per_pair=78, damping=.6,
                  scope="Declared-delay binary gate from paired four-column logs only.")
    emit(HOME / "gate-check.json", report)
    print("Verified", len(pairs), "gates,", conflicts, "conflicts", flush=True)


if __name__ == "__main__":
    if not __debug__ or sys.version_info[:2] != (3, 9):
        raise RuntimeError("Use the independent Python 3.9 interpreter with assertions enabled")
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, choices=range(4, 9), default=6)
    audit(parser.parse_args().workers)
