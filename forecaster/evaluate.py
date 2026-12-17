"""Rolling-origin cross-validation of the forecasting models (report 4.8 / C.1).

Origins are taken in the last `--test-weeks` weeks of a synthetic history; each
model only sees data before the origin. Reports MAE / MAPE on the per-minute
15-minute-ahead forecast and on F_max (the quantity the replica calculator
uses), split into surge-window and normal origins.
"""
from __future__ import annotations

import argparse
import time

import numpy as np
import pandas as pd

from forecaster.models import (FourierWeekly, HoltWintersDaily, SarimaDaily, SeasonalNaiveWeekly,
                               MIN_PER_DAY, MIN_PER_WEEK)
from loadgen.traffic import SURGE_DOW, history

H = 15


def is_surge_window(t: int) -> bool:
    m = t % MIN_PER_WEEK
    return m // MIN_PER_DAY == SURGE_DOW and 8 * 60 <= m % MIN_PER_DAY < 15 * 60


def run(weeks=7, test_weeks=2, step=30, seed=7, sarima=False, sarima_step=240,
        fourier=False):
    y = history(weeks, seed=seed)
    start = (weeks - test_weeks) * MIN_PER_WEEK
    models = [SeasonalNaiveWeekly(), HoltWintersDaily()]
    if sarima:
        models.append(SarimaDaily())
    if fourier:
        models.append(FourierWeekly())
    rows = []
    for M in models:
        st = sarima_step if M.name == "sarima" else step
        t0 = time.time()
        for t in range(start, weeks * MIN_PER_WEEK - H, st):
            f = M.forecast(y[:t], H)
            a = y[t:t + H]
            rows.append(dict(model=M.name, t=t, surge=is_surge_window(t),
                             mae=np.mean(np.abs(a - f)),
                             ape=np.mean(np.abs(a - f) / np.maximum(a, 1e-6)) * 100,
                             fmax_pred=f.max(), fmax_act=a.max()))
        print(f"{M.name}: {time.time() - t0:.1f}s")
    return pd.DataFrame(rows)


def summarise(df: pd.DataFrame) -> pd.DataFrame:
    def agg(g):
        return pd.Series({
            "n": len(g), "MAE": g.mae.mean(), "MAPE_%": g.ape.mean(),
            "Fmax_MAPE_%": (np.abs(g.fmax_pred - g.fmax_act) / g.fmax_act).mean() * 100,
            "under_%": (g.fmax_pred < 0.9 * g.fmax_act).mean() * 100})
    out = []
    for name, sel in (("all", df), ("surge", df[df.surge]), ("normal", df[~df.surge])):
        r = sel.groupby("model").apply(agg).reset_index()
        r.insert(1, "origins", name)
        out.append(r)
    return pd.concat(out).round(2)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sarima", action="store_true")
    ap.add_argument("--fourier", action="store_true")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default="results/forecast_cv")
    a = ap.parse_args()
    df = run(sarima=a.sarima, fourier=a.fourier, seed=a.seed)
    df.to_csv(a.out + "_raw.csv", index=False)
    s = summarise(df)
    s.to_csv(a.out + "_summary.csv", index=False)
    print(s.to_string(index=False))
