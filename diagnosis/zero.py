"""Offline two-endpoint diagnostics. No injected labels or physical trial parameters."""
from math import sqrt

import numpy as np

from detector import BANK
from weak import average_pair, compare, estimate

LIMIT = 3.30
CONFIRM = 1.645
RAMP = np.arange(5, 595) / 599.
SENSOR = ("bias", "drift")


def static_fit(samples):
    """Two columns in metres, before and after a dynamic run at a known zero."""
    z = np.asarray(samples, dtype=float)
    if z.shape not in ((600, 2), (150, 2)) or not np.isfinite(z).all():
        raise ValueError("Expected 150 or 600 pairs of finite zero readings")
    n = len(z)
    p, q = z.mean(axis=0)
    rho = float(np.clip(1. - np.mean(np.diff(z, axis=0)**2) / .00005, 0., .95))
    j = np.arange(1, n)
    se = .005 * sqrt(n + 2 * np.sum((n - j) * rho**j)) / n
    c, d = (p + q) / (sqrt(2.) * se), q / se
    label = "bias" if abs(c) >= abs(d) else "drift"
    value = (p + q) / 2 if label == "bias" else q
    score = max(abs(c), abs(d))
    if not np.isfinite([p, q, se, c, d]).all():
        raise ValueError("Zero readings out of range")
    return dict(before_mm=float(p * 1000), after_mm=float(q * 1000), rho=rho,
                se_mm=se * 1000, constant=float(c), ramp=float(d),
                cause=label, score=float(score), estimate_mm=float(value * 1000))


def projections(a, b, lag, fit, n):
    """Signed constant and ramp projections of the measured response mismatch."""
    g = BANK[round(fit["mass"] * 400) - 200]
    r = b[lag+5:lag+595, 2] - a[lag+5:lag+595, 2]
    r = r - np.convolve(b[:, 3] - a[:, 3], g)[5:595]
    rho = fit["rho"]
    sigma = .005 * sqrt((2. / n) * (1 + rho) / (1 - rho))
    return dict(bias=float(r.sum() / (sqrt(len(r)) * sigma)),
                drift=float(RAMP @ r / (np.linalg.norm(RAMP) * sigma)))


def dynamic_decision(fit, templates, upper):
    base = fit["hypothesis"] if fit["score"] > upper else "normal"
    winner = max(SENSOR, key=lambda k: abs(templates[k]))
    high = abs(templates[winner])
    if high > LIMIT and (base in ("normal", "bias") or high > fit["score"]):
        return winner
    return base


def decide_static(single, templates, fit, guard=False):
    signed = templates[fit["cause"]]
    corroborated = signed * fit["estimate_mm"] > 0 and abs(signed) > CONFIRM
    use = fit["score"] > LIMIT and (not guard or corroborated)
    middle = fit["estimate_mm"] / (2 if fit["cause"] == "drift" else 1)
    return fit["cause"] if use else single, middle if use else 0., int(use)


def zero_options(single, templates, samples):
    result = {}
    for name, z in (("short", samples[:150]), ("long", samples)):
        fit = static_fit(z)
        result.update({name + "_" + k: v for k, v in fit.items()})
        methods = ["zero6"] if name == "short" else ["zero24", "guard24"]
        for key in methods:
            outcome, middle, use = decide_static(single, templates, fit, key == "guard24")
            result.update({key: outcome, key + "_mid_mm": middle, key + "_used": use})
    return result


def diagnose(a, b, again_a, again_b, lag, samples, cut):
    first = estimate(a, b, lag)
    one = projections(a, b, lag, first, 1)
    initial = first["hypothesis"] if first["score"] > cut["U"] else "normal"
    # Finish every static decision before touching the second dynamic pair.
    options = zero_options(initial, one, samples)
    pooled = average_pair(a, b, again_a, again_b, lag)
    two = projections((a + again_a) / 2, (b + again_b) / 2, lag, pooled, 2)
    prior = compare(first, pooled, cut)
    return dict(single05=initial, selective05=prior["selective"], repeat05=prior["repeat"],
                repeat24=dynamic_decision(pooled, two, cut["U"]),
                first_score=first["score"], first_mass=first["mass"],
                first_c=one["bias"], first_d=one["drift"], pooled_score=pooled["score"],
                pooled_mass=pooled["mass"], pooled_c=two["bias"], pooled_d=two["drift"], **options)
