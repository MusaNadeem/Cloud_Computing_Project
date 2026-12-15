"""Aggregate runs -> results/summary.csv and results/summary.md"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from analysis.metrics import all_runs

ROOT = Path(__file__).resolve().parent.parent
COLS = ["pod_hours", "mean_pods", "under_min", "over_pct", "avg_excess_pods", "reversals_per_h",
        "error_pct", "p50_ok_ms", "p95_ok_ms", "p99_ok_ms", "slo_violation_time_pct", "fmax_mape_pct"]


def main():
    runs = all_runs(ROOT / "results/runs")
    runs.to_csv(ROOT / "results/per_run.csv", index=False)
    g = runs.groupby("scenario")
    mean = g[[c for c in COLS if c in runs]].mean().round(2)
    mean.insert(0, "runs", g.size())
    mean.to_csv(ROOT / "results/summary.csv")
    (ROOT / "results/summary.md").write_text(mean.to_markdown() + "\n")
    print(mean.to_string())


if __name__ == "__main__":
    main()
