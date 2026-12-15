"""Synthetic seasonal traffic (labelled SYNTHETIC in all reports).

Demand is a function of simulated time (minutes since Monday 00:00). It has a
daily cycle, a weekend dip and one recurring weekly "registration" surge
(Wednesday 10:00) that follows the profile in Appendix C.2 of the Assignment 2
report, multiplied by SCALE so that it fits on a laptop (6000 -> 180 req/s).
"""
from __future__ import annotations

import numpy as np

SCALE = 0.03
SURGE_DOW = 2  # Wednesday (Monday = 0)
MIN_PER_DAY = 1440
MIN_PER_WEEK = 7 * MIN_PER_DAY

# (hour, req/s at design scale). Surge day follows Appendix C.2.
_SURGE_DAY = [(0, 300), (6, 300), (9, 1600), (9.9, 1600), (10, 6000),
              (13.5, 6000), (14.5, 1600), (23, 300), (24, 300)]
_NORMAL_DAY = [(0, 300), (6, 300), (9, 1000), (12, 1600), (17, 1400),
               (20, 800), (23, 300), (24, 300)]


def _profile(points, hour: np.ndarray) -> np.ndarray:
    xs, ys = zip(*points)
    return np.interp(hour, xs, ys)


def base_rate(sim_min: np.ndarray | float) -> np.ndarray:
    """Noise-free demand in req/s at simulated minute-of-week `sim_min`."""
    m = np.atleast_1d(np.asarray(sim_min, dtype=float)) % MIN_PER_WEEK
    dow = (m // MIN_PER_DAY).astype(int)
    hour = (m % MIN_PER_DAY) / 60.0
    out = np.where(dow == SURGE_DOW, _profile(_SURGE_DAY, hour),
                   _profile(_NORMAL_DAY, hour))
    weekend = dow >= 5
    out = np.where(weekend, out * 0.6, out)
    return out * SCALE


def history(weeks: int = 6, seed: int = 7, noise: float = 0.05) -> np.ndarray:
    """Per-minute demand for `weeks` past weeks (ends at Sunday 23:59)."""
    rng = np.random.default_rng(seed)
    n = weeks * MIN_PER_WEEK
    t = np.arange(n)
    y = base_rate(t)
    # slow AR(1) multiplicative noise + small white noise
    ar = np.zeros(n)
    for i in range(1, n):
        ar[i] = 0.98 * ar[i - 1] + rng.normal(0, noise * 0.2)
    y = y * np.exp(ar + rng.normal(0, noise * 0.4, n))
    return np.maximum(y, 0.5)


def live_rate(sim_min: float, spike=None) -> float:
    """Demand used by the load generator at simulated minute `sim_min`.

    `spike` = (start_min, duration_min, multiplier) injects an unforecastable
    burst (forecast-miss scenario).
    """
    r = float(base_rate(sim_min)[0])
    if spike:
        s, d, k = spike
        if s <= (sim_min % MIN_PER_WEEK) < s + d:
            r *= k
    return r


def live_noise(n_min: int, seed: int = 99, noise: float = 0.05) -> np.ndarray:
    """Independent noise realisation for the live run (history uses seed 7)."""
    rng = np.random.default_rng(seed)
    ar = np.zeros(n_min)
    for i in range(1, n_min):
        ar[i] = 0.98 * ar[i - 1] + rng.normal(0, noise * 0.2)
    return np.exp(ar + rng.normal(0, noise * 0.4, n_min))
