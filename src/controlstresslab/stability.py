"""Engineering decay checks, separate from numerical Schur boundary classification.

These checks concern one autonomous unsaturated sampled matrix. They do not
certify a continuous parameter family, switched delays or actuator saturation.
"""
import math
import numpy as np


def decay_summary(matrix, dt_s):
    a = np.asarray(matrix, dtype=float)
    if a.ndim != 2 or not len(a) or a.shape[0] != a.shape[1] or not np.isfinite(a).all():
        raise ValueError("需要有限非空方阵")
    if not math.isfinite(dt_s) or dt_s <= 0:
        raise ValueError("采样周期必须为正有限数")
    values, vectors = np.linalg.eig(a)
    radius = float(max(abs(values)))
    residual = float(np.linalg.norm(a @ vectors - vectors * values) / max(1., np.linalg.norm(a)))
    resolved = math.isfinite(residual) and residual <= 1e-8
    stable = resolved and radius < 1. - 1e-8
    # Null means finite-step decay (rho=0); avoid non-JSON infinities.
    rate = -math.log(radius) / dt_s if radius > 0 else None
    return dict(spectral_radius=radius, eigen_residual=residual, numerically_stable=stable,
                decay_rate_per_s=rate, finite_step_decay=resolved and radius == 0,
                modal_efold_s=1./rate if stable and rate is not None else (0. if stable else None),
                scope="one fixed unsaturated sampled matrix; modal times are not settling guarantees")


def meets_decay(summary, required_rate_per_s):
    if not math.isfinite(required_rate_per_s) or required_rate_per_s <= 0:
        raise ValueError("衰减要求必须为正有限数")
    return bool(summary["numerically_stable"] and
                (summary["finite_step_decay"] or summary["decay_rate_per_s"] >= required_rate_per_s))
