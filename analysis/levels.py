"""Deliverable 3, section 3.3: Low / Normal / Peak demand table from the level_* runs.

    python -m analysis.levels

Uses the last 120 simulated minutes of each run (after the pre-roll, `table_from` in the scenario).
Costs use the Assignment 2 AWS prices from analysis/cost.py. Writes results/levels_table.md and
results/levels_per_run.csv.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from analysis import cost

ROOT = Path(__file__).resolve().parent.parent
LEVELS = {"level_low": "Low", "level_normal": "Normal", "level_peak": "Peak"}
REQ_PER_USER = 0.5            # req/s per concurrent user, Assignment 2 section 1.7
POD_CPU = 0.2                 # requested vCPU per app pod, k8s/app.yaml
POD_MEM_LIMIT_MIB = 192       # k8s/app.yaml
PLATFORM_CONTAINERS = 2       # PredictScale agent + control plane
REF_FACTOR = (1 / cost.SCALE) * (cost.PROTO_CAPACITY / cost.REF_CAPACITY)   # prototype pod -> reference pods


def node_cost_per_hour(pods: float, per_node: int) -> float:
    nodes = max(cost.MIN_NODES, math.ceil(pods / per_node - 1e-9))
    return nodes * cost.NODE_PRICE + cost.EKS_PRICE


def one_run(d: Path) -> dict:
    meta = json.loads((d / "meta.json").read_text())
    c, start, frm = meta["compression"], meta["sim_start"], meta["spec"]["table_from"]
    ts = pd.read_csv(d / "timeseries.csv")
    ts = ts[(ts.t_wall_s >= 0) & (ts.t_wall_s <= meta["duration_wall_s"]) & (ts.sim_min_of_week >= frm)]
    raw = pd.read_csv(d / "latency_raw.csv.gz")
    t_from = (frm - start) * 60.0 / c
    raw = raw[raw.t >= t_from]
    wall_s = meta["duration_wall_s"] - t_from
    ok = raw[raw.code == 200]
    ready = ts.ready.ffill().mean()
    cpu = ts.cpu_cores.mean()
    mem = ts.mem_avg_bytes.mean() / 2**20
    offered = ts.offered_rate.mean()
    proto_ph = node_cost_per_hour(ready, int(cost.USABLE_VCPU / POD_CPU + 1e-9))
    ref_ph = node_cost_per_hour(ready * REF_FACTOR, int(cost.USABLE_VCPU / cost.REF_POD_VCPU + 1e-9))
    served = len(ok) / wall_s
    return {
        "level": LEVELS[meta["scenario"]], "rep": meta["rep"],
        "offered_rps": offered, "users": offered / REQ_PER_USER,
        "users_reference": offered / cost.SCALE / REQ_PER_USER,
        "requests_sent": len(raw), "requests_ok": len(ok), "failed_pct": 100 * (1 - len(ok) / max(len(raw), 1)),
        "cpu_cores": cpu, "cpu_util_pct": 100 * cpu / (ready * POD_CPU),
        "mem_per_pod_mib": mem, "mem_util_pct": 100 * mem / POD_MEM_LIMIT_MIB, "mem_total_mib": mem * ready,
        "pods_mean": ready, "pods_min": ts.ready.min(), "pods_max": ts.ready.max(),
        "p50_ms": ok.lat.median(), "p95_ms": ok.lat.quantile(.95), "p99_ms": ok.lat.quantile(.99),
        "throughput_rps": served,
        "restarts": float(ts.restarts.max() - ts.restarts.min()) if "restarts" in ts else np.nan,
        "cost_proto_per_h": proto_ph, "cost_ref_per_h": ref_ph,
        "cost_ref_per_million": ref_ph / (offered / cost.SCALE * 3600 / 1e6),
        "window_sim_min": (meta["sim_end"] - frm), "window_wall_s": wall_s,
    }


def main():
    rows = [one_run(d) for d in sorted((ROOT / "results/runs").glob("level_*_rep*")) if (d / "meta.json").exists()]
    if not rows:
        raise SystemExit("no level runs found")
    df = pd.DataFrame(rows)
    df.to_csv(ROOT / "results/levels_per_run.csv", index=False)
    m = df.groupby("level").mean(numeric_only=True).reindex(["Low", "Normal", "Peak"])
    n = df.groupby("level").size().reindex(["Low", "Normal", "Peak"])
    f = lambda v, p=0: f"{v:,.{p}f}"   # noqa: E731
    table = {
        "Number of users (prototype; reference workload)": [f"{f(r.users)}; {f(r.users_reference)}" for r in m.itertuples()],
        "Requests processed (120 sim-min window)": [f"{f(r.requests_ok)} ({f(r.failed_pct, 2)} % failed)" for r in m.itertuples()],
        "CPU utilization (of requested CPU, app pods)": [f"{f(r.cpu_util_pct)} % ({f(r.cpu_cores, 2)} cores)" for r in m.itertuples()],
        "Memory utilization (per pod, of 192 MiB limit)": [f"{f(r.mem_util_pct)} % ({f(r.mem_per_pod_mib)} MiB; {f(r.mem_total_mib)} MiB total)" for r in m.itertuples()],
        "Containers (app pods, mean and range; +2 PredictScale)": [f"{f(r.pods_mean, 1)} ({f(r.pods_min)}-{f(r.pods_max)})" for r in m.itertuples()],
        "Response time p50 / p95 (successful requests)": [f"{f(r.p50_ms)} / {f(r.p95_ms)} ms" for r in m.itertuples()],
        "Throughput (successful requests per second)": [f"{f(r.throughput_rps, 1)} req/s" for r in m.itertuples()],
        "Estimated operating cost, prototype scale (AWS)": [f"${f(r.cost_proto_per_h, 3)}/h" for r in m.itertuples()],
        "Estimated operating cost, reference workload": [f"${f(r.cost_ref_per_h, 3)}/h (${f(r.cost_ref_per_million, 3)} per million requests)" for r in m.itertuples()],
    }
    out = pd.DataFrame(table, index=[f"{lvl} ({n[lvl]} runs)" for lvl in m.index]).T
    out.index.name = "Performance metric"
    md = ("# Low / Normal / Peak demand (Deliverable 3, section 3.3)\n\n"
          "Predictive policy (floor + reactive HPA), synthetic traffic, 12x time compression. Means over runs; "
          "last 120 simulated minutes of each run. Users = offered req/s / 0.5 (Assignment 2, section 1.7). "
          "Costs: Assignment 2 AWS prices (m5.large $0.096/h, EKS $0.10/h, at least 2 nodes), "
          "worker nodes + EKS only. Per-run values: `results/levels_per_run.csv`.\n\n"
          + out.to_markdown() + "\n")
    (ROOT / "results/levels_table.md").write_text(md)
    print(md)


if __name__ == "__main__":
    main()
