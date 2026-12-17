"""Per-run metrics (Assignment 2, table 18) computed from results/runs/<run>/."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

CAPACITY = 35.0   # req/s per pod, docs/calibration.md
SLO_P95_MS = 300.0
TARGET_UTIL = 0.75
H = 15


def load_run(d: Path):
    meta = json.loads((d / "meta.json").read_text())
    ts = pd.read_csv(d / "timeseries.csv")
    lat = pd.read_csv(d / "latency_bins.csv")
    dur = meta["duration_wall_s"]
    ts = ts[(ts.t_wall_s >= 0) & (ts.t_wall_s <= dur)].copy()
    for c in ("ready", "replicas", "hpa_min", "floor", "forecast_fmax"):
        if c in ts:
            ts[c] = ts[c].ffill().bfill()
    return meta, ts.reset_index(drop=True), lat


def reversals(series: pd.Series) -> int:
    """Scale-direction reversals: sign flips between consecutive non-zero changes."""
    d = np.sign(series.diff().dropna().to_numpy())
    d = d[d != 0]
    return int((d[1:] != d[:-1]).sum()) if len(d) > 1 else 0


def run_metrics(d: Path) -> dict:
    meta, ts, lat = load_run(d)
    c = meta["compression"]
    step_sim = float(np.median(np.diff(ts.t_wall_s))) * c / 60.0      # sim minutes per sample
    sim_hours = len(ts) * step_sim / 60.0
    demand, ready = ts.offered_rate.to_numpy(), ts.ready.to_numpy()
    need = np.ceil(demand / (CAPACITY * TARGET_UTIL))   # pods needed at the 75 % design utilisation
    under = demand > ready * CAPACITY
    excess = np.clip(ready - need, 0, None)
    st = meta.get("stats", {})
    bad_bins = ((lat.p95 > SLO_P95_MS) | (lat.errors > 0)).mean() * 100
    out = dict(
        scenario=meta["scenario"], rep=meta["rep"],
        sim_hours=round(sim_hours, 2),
        pod_hours=float(ready.sum() * step_sim / 60.0),
        mean_pods=float(ready.mean()), max_pods=float(ready.max()),
        under_min=float(under.sum() * step_sim), under_pct=float(under.mean() * 100),
        over_pct=float((excess > 0).mean() * 100), avg_excess_pods=float(excess.mean()),
        reversals=reversals(ts.replicas), reversals_per_h=reversals(ts.replicas) / sim_hours,
        n=st.get("n", math.nan), error_pct=st.get("error_pct", math.nan), p50_ok_ms=st.get("p50_ok_ms", math.nan), p95_ok_ms=st.get("p95_ok_ms", math.nan),
        p99_ok_ms=st.get("p99_ok_ms", math.nan), p95_all_ms=st.get("p95_all_ms", math.nan), slo_violation_time_pct=float(bad_bins),
    )
    if ts.forecast_fmax.notna().any() and ts.floor.notna().any() and meta["spec"]["mode"] == "predictive":
        steps = int(round(H / step_sim))
        fut = pd.Series(demand).rolling(steps).max().shift(-steps).to_numpy()
        ok = ~np.isnan(fut) & (fut > 1)
        f = ts.forecast_fmax.to_numpy()
        out["fmax_mape_pct"] = float(np.mean(np.abs(f[ok] - fut[ok]) / fut[ok]) * 100) if ok.any() else math.nan
        out["fallback_time_pct"] = float((ts.fallback.fillna(0) > 0).mean() * 100)
        if "hw_selected" in ts and ts.hw_selected.notna().any():
            out["holt_winters_selected_pct"] = float((ts.hw_selected.fillna(0) > 0).mean() * 100)
    return out


def all_runs(root: Path) -> pd.DataFrame:
    rows = []
    for d in sorted(root.glob("*_rep*")):
        if (d / "meta.json").exists():
            rows.append(run_metrics(d))
    return pd.DataFrame(rows)
