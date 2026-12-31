"""Offline diagnostics for repeatable paired logs, using only four measured columns."""
from math import sqrt

import numpy as np

from detector import WINDOW, solve, spectra


def validate(log):
    if log.shape != (600, 4) or not np.isfinite(log).all():
        raise ValueError("Expected 600 finite samples of time, reference, measurement, applied force")
    if (not np.allclose(log[:, 0], np.arange(600) / 50, atol=1e-10, rtol=0)
            or not np.array_equal(log[:, 1], np.where(np.arange(600) < 25, 0., .5))
            or np.max(np.abs(log[:, 3])) > 5.):
        raise ValueError("Expected a 20 ms timebase, 0.5 m step at 0.50 s and applied force within ±5 N")


def estimate(source, target, delay, n=1):
    """Fit a single pair or the pointwise average of two independent pairs."""
    if type(delay) is not int or not 0 <= delay <= 5 or n not in (1, 2):
        raise ValueError("Invalid delay or replication count")
    for log in (source, target):
        validate(log)
    du = target[:, 3] - source[:, 3]
    response = np.fft.irfft(spectra() * np.fft.rfft(du, 1200), n=1200)[:, WINDOW]
    a = source[5 + delay:595 + delay, 2]
    b = target[:, 2]
    difference = b[5 + delay:595 + delay] - a
    index = int(np.sum((response - difference) ** 2, axis=1).argmin())
    residual = difference - response[index]
    _, winner, gain, _ = solve(b, a + response[index], delay, index)
    rho = float(np.clip(1. - n * np.mean(np.diff(residual) ** 2) / .0001, 0., .95))
    adjusted = gain * sqrt(n * (1. - rho) / (1. + rho))
    return dict(hypothesis=winner, mass=(index + 200) / 400, rho=rho, gain=gain, score=adjusted)


def average_pair(a, b, again_a, again_b, delay):
    for log in (a, b, again_a, again_b):
        validate(log)
    return estimate((a + again_a) / 2., (b + again_b) / 2., delay, n=2)


def needs_repeat(first, thresholds):
    return thresholds["L"] < first["score"] <= thresholds["U"]


def decide(first, thresholds, second=None):
    """A pending repeat is explicit, never silently treated as normal."""
    if first["score"] > thresholds["U"]:
        return first["hypothesis"]
    if not needs_repeat(first, thresholds):
        return "normal"
    if second is None:
        return "repeat"
    return second["hypothesis"] if second["score"] > thresholds["U"] else "normal"


def compare(first, second, cut):
    s = first["score"]
    cause = first["hypothesis"]
    initial = cause if s > cut["U"] else "normal"
    full = initial
    if initial == "normal" and second["score"] > cut["U"]:
        full = second["hypothesis"]
    return dict(legacy=cause if first["gain"] > 5 else "normal",
                raw=cause if first["gain"] > cut["A"] else "normal",
                single=initial, selective=decide(first, cut, second),
                all_negative=full, repeat=int(needs_repeat(first, cut)))
