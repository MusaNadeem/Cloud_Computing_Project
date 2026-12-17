"""Forecasting models. All models share one interface:

    model.forecast(series, h) -> np.ndarray of length h

`series` is the 1-minute request-rate history; index 0 is Monday 00:00 of some
week, so the minute-of-week of index i is i % 10080. The returned array holds
the predicted rate for minutes len(series) .. len(series)+h-1.
"""
from __future__ import annotations

import warnings

import numpy as np

MIN_PER_DAY = 1440
MIN_PER_WEEK = 7 * MIN_PER_DAY

warnings.filterwarnings("ignore")


class SeasonalNaiveWeekly:
    """y(t+k) = y(t+k-1week) x level ratio (recent vs same window last week)."""
    name = "seasonal_naive"

    def __init__(self, period: int = MIN_PER_WEEK, window: int = 15):
        self.period, self.window = period, window

    def forecast(self, series: np.ndarray, h: int = 15) -> np.ndarray:
        n = len(series)
        if n < self.period + self.window:
            return np.full(h, series[-self.window:].mean())
        idx = np.arange(n, n + h) - self.period
        recent = series[-self.window:].mean()
        lastweek = series[n - self.period - self.window:n - self.period].mean()
        ratio = np.clip(recent / max(lastweek, 1e-6), 0.6, 1.6)
        return series[idx] * ratio


class HoltWintersDaily:
    """Multiplicative Holt-Winters (no trend), daily season, 5-minute buckets.

    Smoothing parameters (alpha, gamma) are fitted by statsmodels on the history
    and refreshed every `refit_every` minutes. Between refits the level and
    seasonal indices are advanced with the standard recursion, which is O(n) in
    the number of buckets and takes a few milliseconds.
    """
    name = "holt_winters"
    BUCKET = 5
    PERIOD = 288

    def __init__(self, train_days: int = 14, refit_every: int = 720):
        self.train_days, self.refit_every = train_days, refit_every
        self._alpha, self._gamma = 0.1, 0.1
        self._last_fit = -10**9

    def _buckets(self, series):
        b = self.BUCKET
        m = (len(series) // b) * b
        return np.maximum(series[:m].reshape(-1, b).mean(axis=1), 1e-3)

    def _fit_params(self, y):
        from statsmodels.tsa.holtwinters import ExponentialSmoothing
        res = ExponentialSmoothing(
            y, trend=None, seasonal="mul", seasonal_periods=self.PERIOD,
            initialization_method="estimated").fit()
        self._alpha = float(res.params["smoothing_level"])
        self._gamma = float(res.params["smoothing_seasonal"])

    def _run(self, y):
        P = self.PERIOD
        level = y[:P].mean()
        seas = y[:P] / level
        for i in range(P, len(y)):
            s_old = seas[i % P]
            new_level = self._alpha * (y[i] / s_old) + (1 - self._alpha) * level
            seas[i % P] = self._gamma * (y[i] / new_level) + (1 - self._gamma) * s_old
            level = new_level
        return level, seas

    def forecast(self, series: np.ndarray, h: int = 15) -> np.ndarray:
        n = len(series)
        y = self._buckets(series)[-self.train_days * self.PERIOD:]
        if len(y) < 2 * self.PERIOD:
            return np.full(h, series[-15:].mean())
        if n - self._last_fit >= self.refit_every:
            self._fit_params(y)
            self._last_fit = n
        level, seas = self._run(y)
        # forecast of bucket j (absolute bucket index) uses seas[j % P]; the
        # seasonal array is indexed relative to the start of `y`.
        base = len(y)
        last_complete_min = len(self._buckets(series)) * self.BUCKET
        steps = int(np.ceil((n - last_complete_min + h) / self.BUCKET)) + 1
        f = np.array([level * seas[(base + j) % self.PERIOD] for j in range(steps)])
        per_min = np.repeat(f, self.BUCKET)
        off = n - last_complete_min
        return per_min[off:off + h]


class SarimaDaily:
    """SARIMAX(1,0,0)x(1,1,0,96) on 15-minute buckets, linearly interpolated.

    Heavy: only used in offline cross-validation (forecaster/evaluate.py).
    """
    name = "sarima"
    BUCKET = 15

    def __init__(self, train_days: int = 10):
        self.train_days = train_days
        self._res = None

    def forecast(self, series: np.ndarray, h: int = 15) -> np.ndarray:
        from statsmodels.tsa.statespace.sarimax import SARIMAX
        b = self.BUCKET
        m = (len(series) // b) * b
        y = series[:m].reshape(-1, b).mean(axis=1)[-self.train_days * 96:]
        mod = SARIMAX(y, order=(1, 0, 0), seasonal_order=(1, 1, 0, 96),
                      enforce_stationarity=False, enforce_invertibility=False)
        res = mod.fit(disp=False, maxiter=40)
        f = np.asarray(res.forecast(3))
        xs = np.arange(0, 3) * b + b / 2 + (m - (len(series))) * 0  # bucket centres
        minute_ofs = np.arange(len(series) - m, len(series) - m + h)
        # map each forecast minute to a bucket-centre interpolation
        return np.maximum(np.interp(minute_ofs, xs, f), 0.0)


class FourierWeekly:
    """Least-squares regression of log(rate) on weekly Fourier terms, level-adjusted like SeasonalNaiveWeekly.

    `harmonics` sine/cosine pairs of the 1-week period give a smooth weekly shape
    averaged over `train_weeks` weeks. Offline cross-validation only.
    """
    name = "fourier"
    BUCKET = 5

    def __init__(self, harmonics: int = 336, train_weeks: int = 4, refit_every: int = 1440, window: int = 15):
        self.harmonics, self.train_weeks = harmonics, train_weeks
        self.refit_every, self.window = refit_every, window
        self._coef, self._last_fit = None, -10**9

    def _terms(self, minute):
        a = 2 * np.pi * np.outer(minute / MIN_PER_WEEK, np.arange(1, self.harmonics + 1))
        return np.hstack([np.ones((len(a), 1)), np.sin(a), np.cos(a)])

    def _fit(self, series):
        b, n = self.BUCKET, len(series)
        start = max(0, n - self.train_weeks * MIN_PER_WEEK)
        m = (n - start) // b
        y = series[start:start + m * b].reshape(-1, b).mean(axis=1)
        centres = start + np.arange(m) * b + (b - 1) / 2
        self._coef = np.linalg.lstsq(self._terms(centres), np.log(np.maximum(y, 1e-3)), rcond=None)[0]

    def forecast(self, series: np.ndarray, h: int = 15) -> np.ndarray:
        n = len(series)
        if n < MIN_PER_WEEK + self.window:
            return np.full(h, series[-self.window:].mean())
        if n - self._last_fit >= self.refit_every:
            self._fit(series)
            self._last_fit = n
        shape = np.exp(self._terms(np.arange(n - self.window, n + h)) @ self._coef)
        ratio = np.clip(series[-self.window:].mean() / shape[:self.window].mean(), 0.6, 1.6)
        return shape[self.window:] * ratio


def metrics(actual: np.ndarray, pred: np.ndarray) -> dict:
    actual, pred = np.asarray(actual, float), np.asarray(pred, float)
    mae = float(np.mean(np.abs(actual - pred)))
    mape = float(np.mean(np.abs(actual - pred) / np.maximum(actual, 1e-6)) * 100)
    return {"mae": mae, "mape": mape}
