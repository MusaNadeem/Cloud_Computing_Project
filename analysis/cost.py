"""Cost of each policy from measured pod-hours (replaces the assumed node-hours in Assignment 2, section 5.3).

    python -m analysis.cost                          pod-hours and cost relative to reactive
    python -m analysis.cost --pod-hour-price 0.01    also the cost per surge window, in the currency of the price

There is no default price: take it from Assignment 2, Appendix A.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from analysis.metrics import load_run

ROOT = Path(__file__).resolve().parent.parent
POLICIES = ["fixed", "reactive", "predictive"]   # same 5.5 h surge window, so directly comparable
ASSUMPTIONS = [
    "ASSUMED: cost is proportional to pod-hours, so nodes are added and removed with the pods (no idle node capacity).",
    "ASSUMED: one price per pod-hour for all policies.",
    "EXCLUDED: running the forecaster, agent and monitoring, and the cost of failed requests.",
    "MEASURED: pod-hours over one 5.5 h simulated surge window, not a full day or month. Fixed has a single run.",
    "MEASURED: 'ready' is pod_hours in results/per_run.csv. 'created' also counts pods that exist but are not ready "
    "(from results/runs/); it is closer to what a provider bills, so cost uses it.",
]


def created_pod_hours(run_dir: Path) -> float:
    """Pod-hours of all existing pods, ready or not, in simulated time."""
    meta, ts, _ = load_run(run_dir)
    step_h = ts.t_wall_s.diff().median() * meta["compression"] / 3600.0
    return float(ts.replicas.sum() * step_h)


def cost_table(per_run: pd.DataFrame, price: float | None = None) -> pd.DataFrame:
    """Mean per policy. `per_run` needs scenario, pod_hours (ready) and created_pod_hours."""
    g = per_run[per_run.scenario.isin(POLICIES)].groupby("scenario")
    out = g[["pod_hours", "created_pod_hours"]].mean().reindex(POLICIES)
    out.columns = ["ready pod-hours", "created pod-hours"]
    out.insert(0, "runs", g.size())
    base = out.loc["reactive"]
    out["ready vs reactive %"] = (out["ready pod-hours"] / base["ready pod-hours"] - 1) * 100
    out["created vs reactive %"] = (out["created pod-hours"] / base["created pod-hours"] - 1) * 100
    if price is not None:
        out["cost per window"] = out["created pod-hours"] * price
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pod-hour-price", type=float, help="price of one pod-hour (Assignment 2, Appendix A)")
    a = ap.parse_args()
    runs = pd.read_csv(ROOT / "results/per_run.csv")
    runs = runs[runs.scenario.isin(POLICIES)]
    runs["created_pod_hours"] = [created_pod_hours(ROOT / f"results/runs/{r.scenario}_rep{r.rep}")
                                 for r in runs.itertuples()]
    print(cost_table(runs, a.pod_hour_price).to_markdown(floatfmt=".2f"))
    print()
    for line in ASSUMPTIONS:
        print("-", line)
    if a.pod_hour_price is None:
        print("- No price given, so no money amounts are shown.")


if __name__ == "__main__":
    main()
