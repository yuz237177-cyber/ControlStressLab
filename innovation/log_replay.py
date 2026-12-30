"""Offline, signal-only controller replacement. No plant metadata or simulation truth."""
from dataclasses import dataclass
from functools import lru_cache
import math
import numpy as np

DT = 0.02
START = 60
STEPS = 600
HEADER = ('time_s', 'reference', 'measurement', 'applied_input')
MODES = ('tape', 'oneway', 'nominal', 'fit', 'low', 'high')
MASSES = np.arange(500, 1801, dtype=np.float64) / 1000


@dataclass(frozen=True)
class Fit:
    mass: float
    low: float
    high: float
    residual_mm: float


def validate(log, delay):
    if type(delay) is not int or not 0 <= delay <= 5:
        raise ValueError('固定测量延迟必须为 0 至 5 个采样周期')
    if log.shape != (STEPS, len(HEADER)) or not np.isfinite(log).all():
        raise ValueError('需要完整 600 拍的有限数值')
    if np.max(abs(log[:, 0] - DT*np.arange(STEPS))) > 1e-8:
        raise ValueError('时间须从零开始，每拍 20 ms 且不能漏拍')
    if np.max(abs(log[:, 3])) > 5 + 1e-9:
        raise ValueError('实控力超出 ±5 N 范围')
    if delay and np.max(abs(log[:delay, 2])) > 1e-10:
        raise ValueError('本模型在传感器到达前以零作占位，请核对延迟')


@lru_cache(maxsize=1600)
def model(m):
    """Exact sampled transition for constant force on one interval."""
    if not .5 <= m <= 1.8:
        raise ValueError('质量超出本轮对象范围')
    a = .3/m
    w = math.sqrt(4/m - a*a)
    z = math.exp(-a*DT)
    c, s = z*math.cos(w*DT), z*math.sin(w*DT)/w
    aa, ab, ba, bb = c+a*s, s, -4*s/m, c-a*s
    return aa, ab, ba, bb, (1-aa)/4, -ba/4


@lru_cache(maxsize=1)
def startup_impulses():
    t = np.arange(START)*DT
    a = .3/MASSES[:, None]
    w = np.sqrt(4/MASSES[:, None] - a*a)
    step = .25*(1 - np.exp(-a*t)*(np.cos(w*t)+a*np.sin(w*t)/w))
    return np.diff(step, axis=1, prepend=0.)


def identify(log, delay):
    validate(log, delay)
    # Initial state is zero. No external load is allowed before 1.2 s.
    n = START-delay
    forces = np.pad(log[:n, 3], (n-1, 0))
    history = np.lib.stride_tricks.sliding_window_view(forces, n)[:, ::-1]
    residuals = startup_impulses()[:, :n] @ history.T.copy() - log[delay:START, 2]
    costs = np.einsum('ij,ij->i', residuals, residuals)
    best = int(np.argmin(costs))
    plausible = np.flatnonzero(costs <= costs[best]+9*.005**2)
    return Fit(float(MASSES[best]), float(MASSES[max(0, plausible[0]-1)]),
               float(MASSES[min(len(MASSES)-1, plausible[-1]+1)]),
               math.sqrt(costs[best]/n)*1000)


def run_loop(log, delay, mass, factory, *, feedback=True):
    """Return available measurement, request and applied action. Start from rest."""
    validate(log, delay)
    aa, ab, ba, bb, bx, bv = model(mass)
    controller = factory()
    controller.reset()
    configure = getattr(controller, 'configure_sampling', None)
    if configure:
        configure(DT, delay*DT)
    x = v = 0.
    positions = [0.] * (len(log)+1)
    values = []
    for k, (_, ref, measured, actual) in enumerate(log.tolist()):
        new_y = measured + (positions[k-delay] if k >= delay else 0.)
        request = controller.command(ref, new_y if feedback else measured, DT)
        if not math.isfinite(request):
            raise ArithmeticError(f'第 {k} 拍控制器输出无效')
        applied = min(5., max(-5., request))
        controller.observe_applied(applied)
        values.append((new_y, request, applied))
        diff = applied - actual
        x, v = aa*x+ab*v+bx*diff, ba*x+bb*v+bv*diff
        positions[k+1] = x
    return np.array(values)


def rms(a):
    return float(np.sqrt(np.mean(np.square(a))))


def predict(log, delay, factory, fit=None):
    fit = fit or identify(log, delay)
    one = run_loop(log, delay, fit.mass, factory, feedback=False)
    tape = one.copy()
    tape[:, 0] = log[:, 2]
    result = np.stack([tape, one] + [run_loop(log, delay, mass, factory)
                     for mass in (1.15, fit.mass, fit.low, fit.high)])
    if not np.isfinite(result).all():
        raise ArithmeticError('重演出现非有限数值')
    central = result[3, START:, :]
    scores = dict(sensitivity_mm=1000*max(rms(arr[START:, 0]-central[:, 0]) for arr in result[4:]),
                  mass_width_kg=fit.high-fit.low, change_N=rms(central[:, 2]-log[START:, 3]))
    return result, scores
