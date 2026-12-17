"""NASA-HTTP trace (Internet Traffic Archive): download, count requests per minute, check seasonality.

    python -m loadgen.nasa            # downloads ~37 MB to data/raw/ (git-ignored), prints findings, saves the plot

Only timestamps are read. The archive asks users not to analyse anything beyond
general traffic patterns, so hosts and URLs are ignored.
Source: https://ita.ee.lbl.gov/html/contrib/NASA-HTTP.html
"""
from __future__ import annotations

import argparse
import gzip
import re
import shutil
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from forecaster.models import MIN_PER_DAY, MIN_PER_WEEK, SeasonalNaiveWeekly

URL = "https://ita.ee.lbl.gov/traces/"
FILES = ("NASA_access_log_Jul95.gz", "NASA_access_log_Aug95.gz")
# [01/Jul/1995:00:00:01 -0400]; every line uses the same UTC offset
STAMP = re.compile(rb"\[(\d\d/[A-Z][a-z]{2}/\d{4}:\d\d:\d\d):\d\d -0400\]")


def download(raw_dir: Path) -> list[Path]:
    raw_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for name in FILES:
        path = raw_dir / name
        if not path.exists():
            part = path.with_suffix(".part")     # an interrupted download is never mistaken for a full one
            with requests.get(URL + name, stream=True, timeout=60) as r:
                r.raise_for_status()
                with open(part, "wb") as f:
                    shutil.copyfileobj(r.raw, f)
            part.rename(path)
        paths.append(path)
    return paths


def per_minute(path: Path) -> tuple[pd.Series, int]:
    """Requests per minute (local time, no missing minutes) and the number of unreadable lines."""
    counts, bad = Counter(), 0
    with gzip.open(path, "rb") as f:
        for line in f:
            m = STAMP.search(line)
            if m:
                counts[m.group(1)] += 1
            else:
                bad += 1
    s = pd.Series({datetime.strptime(k.decode(), "%d/%b/%Y:%H:%M"): v for k, v in counts.items()})
    return s.sort_index().asfreq("min", fill_value=0), bad


def longest_gap(s: pd.Series) -> tuple[pd.Timestamp, int]:
    """Start and length (minutes) of the longest run of minutes without any request."""
    zero = s.eq(0)
    runs = zero.groupby((~zero).cumsum()).sum()
    n = int(runs.max())
    end = zero.groupby((~zero).cumsum()).cumsum().idxmax()
    return end - pd.Timedelta(minutes=n - 1), n


def lag_correlation(s: pd.Series, lag_hours: int) -> float:
    h = s.resample("h").sum()
    return float(h.corr(h.shift(lag_hours)))


def backtest(s: pd.Series, h: int = 15, step: int = 30) -> pd.DataFrame:
    """F_max error (MAPE %) of three forecasts after the first week of `s`.

    Per-minute counts are noisy, so they are first averaged over 5 minutes
    (trailing, no future data).
    """
    y = s.rolling(5, min_periods=1).mean().to_numpy()
    model, rows = SeasonalNaiveWeekly(), []
    for t in range(MIN_PER_WEEK + 15, len(y) - h, step):
        actual = y[t:t + h].max()
        preds = {"seasonal_naive_weekly": model.forecast(y[:t], h).max(),
                 "last_week_unscaled": y[t - MIN_PER_WEEK:t - MIN_PER_WEEK + h].max(),
                 "persistence": y[t - 15:t].max()}
        rows += [dict(model=k, ape=abs(p - actual) / actual * 100, under=p < 0.9 * actual) for k, p in preds.items()]
    g = pd.DataFrame(rows).groupby("model")
    return pd.DataFrame({"n": g.size(), "Fmax_MAPE_%": g.ape.mean(), "under_%": g.under.mean() * 100}).round(2)


def plot(jul: pd.Series, aug: pd.Series, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(2, 1, figsize=(7.2, 5), dpi=130)
    for s in (jul, aug):
        hourly = s.resample("h").mean()
        axes[0].plot(hourly.index, hourly, color="#257de0", lw=.8)
    axes[0].set_title("NASA-HTTP trace, hourly mean", fontsize=10)
    axes[0].xaxis.set_major_locator(mdates.WeekdayLocator(byweekday=mdates.MO))
    axes[0].xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    axes[0].set_xlabel("1995 (Mondays marked)", fontsize=9)
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    # one line per week shows how well the weeks repeat
    both = pd.concat([jul, aug]).resample("h").mean().dropna()
    for _, w in both.groupby(pd.Grouper(freq="W-SUN")):
        x = w.index.dayofweek + w.index.hour / 24
        if len(w) == 168:
            axes[1].plot(x, w, color="#257de0", lw=.8, alpha=.5)
    axes[1].set_xticks(np.arange(7) + .5, days)
    axes[1].set_title("The same data by day of week, one line per complete week", fontsize=10)
    for ax in axes:
        ax.set_ylabel("Requests per minute", fontsize=9)
        ax.tick_params(labelsize=8)
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(color="#ececec", lw=.6)
    fig.tight_layout()
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    ap.add_argument("--plot", type=Path, default=Path("docs/img/nasa_trace.png"))
    a = ap.parse_args()

    (jul, bad_jul), (aug, bad_aug) = (per_minute(p) for p in download(a.raw_dir))
    for name, s, bad in (("July", jul, bad_jul), ("August", aug, bad_aug)):
        start, gap = longest_gap(s)
        print(f"{name}: {s.index[0]} to {s.index[-1]}, {s.sum()} requests, {bad} unreadable lines, "
              f"longest gap {gap} min from {start}")
    start, gap = longest_gap(aug)
    aug = aug[start + pd.Timedelta(minutes=gap):]     # August is used after the server shutdown only
    for name, s in (("July", jul), ("August after the shutdown", aug)):
        daily = s.resample("D").sum()[lambda d: s.resample("D").size() == MIN_PER_DAY]
        week, weekend = daily[daily.index.dayofweek < 5], daily[daily.index.dayofweek >= 5]
        hour = s.groupby(s.index.hour).mean()
        print(f"\n{name}: {len(daily)} complete days, mean {s.mean():.1f} req/min, busiest minute {s.max()}")
        print(f"  correlation of hourly counts: 1 day {lag_correlation(s, 24):.2f}, 1 week {lag_correlation(s, 168):.2f}")
        print(f"  busiest / quietest hour of day {hour.max() / hour.min():.1f} "
              f"({hour.idxmax()}:00 / {hour.idxmin()}:00), weekend / weekday {weekend.mean() / week.mean():.2f}")
        print(f"  busiest day {daily.idxmax():%a %d %b}: {daily.max()} requests, {daily.max() / week.median():.2f} x median weekday")
        for dow, g in daily.groupby(daily.index.dayofweek):
            print(f"    {g.index[0]:%a}: {', '.join(str(v) for v in g)}")
        print(backtest(s).to_string())
    plot(jul, aug, a.plot)


if __name__ == "__main__":
    main()
