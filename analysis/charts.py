"""Charts for the report (static PNGs, light surface, colours from the validated default palette)."""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from analysis.metrics import CAPACITY, load_run

ROOT = Path(__file__).resolve().parent.parent
RUNS, OUT = ROOT / "results/runs", ROOT / "results/figures"
BLUE, ORANGE, AQUA, INK, GREY = "#257de0", "#f47230", "#00b894", "#191919", "#8a8a8a"
COL = {"predictive": BLUE, "reactive": ORANGE, "fixed": AQUA,
       "spike_predictive": BLUE, "spike_reactive": ORANGE, "failure": BLUE}
NAME = {"predictive": "Predictive floor + HPA", "reactive": "Reactive HPA", "fixed": "Fixed reserve"}

plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.edgecolor": "#bbbbbb", "axes.labelcolor": "#444", "xtick.color": "#444",
                     "ytick.color": "#444", "axes.grid": True, "grid.color": "#ececec", "grid.linewidth": .6,
                     "figure.dpi": 150, "savefig.bbox": "tight"})


def hour(ts):
    return (ts.sim_min_of_week % 1440) / 60.0


def _run(name, rep=1):
    p = RUNS / f"{name}_rep{rep}"
    return load_run(p) if (p / "meta.json").exists() else None


def fig_surge(rep=1):
    runs = {n: _run(n, rep) for n in ("reactive", "predictive")}
    if not all(runs.values()):
        return
    fig, axes = plt.subplots(3, 1, figsize=(7.2, 7), sharex=True, gridspec_kw={"height_ratios": [1.3, 1, 1]})
    ax = axes[0]
    _, t, _ = runs["predictive"]
    ax.plot(hour(t), t.offered_rate / CAPACITY, color=GREY, lw=1.6)
    ax.text(hour(t).iloc[len(t) // 8], t.offered_rate.iloc[len(t) // 8] / CAPACITY + 0.7, "Demand (pods needed at 100%)", color="#444")
    for n, (_, ts, _) in runs.items():
        ax.step(hour(ts), ts.ready, where="post", color=COL[n], lw=2)
    ax.step(hour(t), t.floor, where="post", color=BLUE, lw=1, ls="--")
    ax.set_ylabel("Ready pods")
    ax.set_title("Surge day: ready pods vs. demand")
    ax.legend(handles=[plt.Line2D([], [], color=COL[n], lw=2, label=NAME[n]) for n in runs] +
              [plt.Line2D([], [], color=BLUE, lw=1, ls="--", label="Predictive floor (minReplicas)")], frameon=False, loc="upper right")
    ax = axes[1]
    for n, (_, ts, lat) in runs.items():
        _, _, lb = runs[n]
        meta = runs[n][0]
        sim = meta["sim_start"] + lb.t_wall_s * meta["compression"] / 60.0
        ax.plot((sim % 1440) / 60.0, lb.p95.clip(upper=6000), color=COL[n], lw=1.4)
    ax.axhline(300, color="#444", lw=.8, ls=":")
    ax.text(hour(t).iloc[1], 380, "SLO: p95 300 ms", color="#444", fontsize=8)
    ax.set_yscale("log"); ax.set_ylabel("p95 latency (ms, log)")
    ax = axes[2]
    for n, (_, ts, lat) in runs.items():
        meta = runs[n][0]
        lb = runs[n][2]
        sim = meta["sim_start"] + lb.t_wall_s * meta["compression"] / 60.0
        ax.plot((sim % 1440) / 60.0, 100 * lb.errors / lb.n, color=COL[n], lw=1.4)
    ax.set_ylabel("Failed requests (%)"); ax.set_xlabel("Simulated hour of day (Wednesday)")
    fig.savefig(OUT / "fig_surge_day.png"); plt.close(fig)


def fig_forecast(rep=1):
    r = _run("predictive", rep)
    if not r:
        return
    meta, t, _ = r
    fig, ax = plt.subplots(figsize=(7.2, 3))
    ax.plot(hour(t), t.offered_rate, color=GREY, lw=1.6)
    ax.plot(hour(t), t.forecast_fmax, color=BLUE, lw=1.6)
    ax.text(hour(t).iloc[5], t.offered_rate.iloc[5] + 12, "Offered demand", color="#444")
    ax.text(hour(t).iloc[len(t) // 2 + 40], t.forecast_fmax.max() * 0.82, "Forecast: max of next 15 min", color=BLUE)
    ax.set_ylabel("Request rate (req/s)"); ax.set_xlabel("Simulated hour of day")
    ax.set_title("Forecast vs. actual demand (predictive run)")
    fig.savefig(OUT / "fig_forecast.png"); plt.close(fig)


def fig_bars():
    f = ROOT / "results/summary.csv"
    if not f.exists():
        return
    s = pd.read_csv(f, index_col=0)
    names = [n for n in ("fixed", "reactive", "predictive") if n in s.index]
    fig, axes = plt.subplots(1, 3, figsize=(7.4, 2.8))
    for ax, (col, ttl) in zip(axes, [("pod_hours", "Pod-hours"), ("under_min", "Minutes below capacity"),
                                       ("error_pct", "Failed requests (%)")]):
        ax.bar([NAME[n] .split(" ")[0] for n in names], [s.loc[n, col] for n in names],
               color=[COL[n] for n in names], width=.55)
        for i, n in enumerate(names):
            ax.text(i, s.loc[n, col], f"{s.loc[n, col]:.1f}", ha="center", va="bottom", fontsize=8)
        ax.set_title(ttl, fontsize=9); ax.grid(axis="x", visible=False)
    fig.tight_layout(); fig.savefig(OUT / "fig_summary_bars.png"); plt.close(fig)


def fig_scenario(a, b, fname, title, c_extra=None):
    runs = {n: _run(n, 1) for n in (a, b)}
    if not all(runs.values()):
        return
    fig, axes = plt.subplots(2, 1, figsize=(7.2, 4.6), sharex=True)
    for n, (meta, ts, lb) in runs.items():
        lab = "Reactive HPA" if "reactive" in n else "Predictive floor + HPA"
        axes[0].step(hour(ts), ts.ready, where="post", color=COL[n], lw=2, label=lab)
        sim = meta["sim_start"] + lb.t_wall_s * meta["compression"] / 60.0
        axes[1].plot((sim % 1440) / 60.0, lb.p95.clip(upper=6000), color=COL[n], lw=1.4)
    t = list(runs.values())[0][1]
    axes[0].plot(hour(t), t.offered_rate / CAPACITY, color=GREY, lw=1.4, label="Demand (pods needed)")
    axes[0].set_ylabel("Ready pods"); axes[0].legend(frameon=False); axes[0].set_title(title)
    axes[1].axhline(300, color="#444", lw=.8, ls=":"); axes[1].set_yscale("log")
    axes[1].set_ylabel("p95 latency (ms, log)"); axes[1].set_xlabel("Simulated hour of day")
    fig.savefig(OUT / fname); plt.close(fig)


def fig_failure():
    r = _run("failure", 1)
    if not r:
        return
    meta, t, lb = r
    fig, ax = plt.subplots(figsize=(7.2, 3))
    ax.plot(hour(t), t.offered_rate / CAPACITY, color=GREY, lw=1.4, label="Demand (pods needed)")
    ax.step(hour(t), t.ready, where="post", color=BLUE, lw=2, label="Ready pods")
    ax.step(hour(t), t.hpa_min, where="post", color=BLUE, lw=1, ls="--", label="HPA minReplicas")
    kill = meta["spec"]["kill_cp_at"] % 1440 / 60.0
    ax.axvline(kill, color="#444", lw=.8, ls=":"); ax.text(kill + .02, ax.get_ylim()[1] * .9, "control plane killed", color="#444", fontsize=8)
    ax.set_ylabel("Pods"); ax.set_xlabel("Simulated hour of day"); ax.legend(frameon=False, loc="upper left")
    ax.set_title("Forecaster failure: reactive path keeps scaling")
    fig.savefig(OUT / "fig_failure.png"); plt.close(fig)


def fig_forecast_cv():
    f = ROOT / "results/forecast_cv_summary.csv"
    if not f.exists():
        return
    s = pd.read_csv(f)
    s = s[s.origins.isin(["surge", "normal"])]
    fig, ax = plt.subplots(figsize=(5.4, 2.8))
    models = ["seasonal_naive", "sarima", "holt_winters"]
    cols = {"seasonal_naive": BLUE, "sarima": ORANGE, "holt_winters": AQUA}
    w = .26
    for i, m in enumerate(models):
        v = [s[(s.model == m) & (s.origins == o)]["MAPE_%"].iloc[0] for o in ("normal", "surge")]
        ax.bar([j + (i - 1) * w for j in range(2)], v, w, color=cols[m], label=m.replace("_", " "))
    ax.axhline(15, color="#444", lw=.8, ls=":"); ax.text(1.45, 16, "target 15 %", color="#444", fontsize=8, ha="right")
    ax.set_xticks([0, 1]); ax.set_xticklabels(["Ordinary origins", "Surge-day origins"]); ax.set_yscale("log")
    ax.set_ylabel("MAPE (%, log), 15-min horizon"); ax.legend(frameon=False, fontsize=8); ax.grid(axis="x", visible=False)
    fig.savefig(OUT / "fig_forecast_cv.png"); plt.close(fig)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    fig_forecast_cv(); fig_surge(); fig_forecast(); fig_bars(); fig_failure()
    fig_scenario("spike_reactive", "spike_predictive", "fig_spike.png", "Forecast miss: unforecast x3.5 burst (Thursday)")
    print("figures written to", OUT)
