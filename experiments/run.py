"""Run one experiment: python -m experiments.run <scenario> [--rep N] [--compression 12]"""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import threading
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from experiments.scenarios import SCENARIOS
from loadgen.replay import run as run_load, trace_rate_fn

URL = "http://localhost:30080/work"
PROM = "http://localhost:30090"
CP = "http://localhost:18080"
INITIAL_REPLICAS = 3
ROOT = Path(__file__).resolve().parent.parent


def sh(*cmd, check=True):
    return subprocess.run(cmd, check=check, capture_output=True, text=True).stdout.strip()


def kube(*a, check=True):
    return sh("kubectl", *a, check=check)


def wait_ready(n, timeout=180):
    t0 = time.time()
    while time.time() - t0 < timeout:
        out = kube("-n", "demo", "get", "deploy", "webapp", "-o", "jsonpath={.status.readyReplicas}/{.status.replicas}")
        if out.split("/")[0] == str(n) and out.split("/")[1] == str(n):
            return
        time.sleep(2)
    raise RuntimeError(f"timeout waiting for {n} ready replicas")


def reset_cluster(sc, c):
    # Stop the agent FIRST and wait until it is gone: a dying agent used to patch the fresh HPA
    # with a stale floor (contaminated spike_reactive rep 2 with minReplicas=3).
    kube("-n", "predictscale", "scale", "deploy/agent", "--replicas=0")
    kube("-n", "predictscale", "wait", "--for=delete", "pod", "-l", "app=agent", "--timeout=90s", check=False)
    kube("-n", "demo", "delete", "hpa", "webapp", "--ignore-not-found")
    n = sc.get("replicas", INITIAL_REPLICAS)
    kube("-n", "demo", "scale", "deploy/webapp", f"--replicas={n}")
    wait_ready(n)
    if sc["mode"] in ("reactive", "predictive"):
        kube("apply", "-f", str(ROOT / sc.get("hpa", "k8s/hpa-reactive.yaml")))
        got = kube("-n", "demo", "get", "hpa", "webapp", "-o", "jsonpath={.spec.minReplicas}")
        if got != "1":
            raise RuntimeError(f"HPA minReplicas is {got} at start, expected 1")
    if sc["mode"] == "predictive":
        env = {"FALLBACK_HOLD_ON_UNDERFORECAST": "false", **sc.get("cp_env", {})}
        kube("-n", "predictscale", "set", "env", "deploy/controlplane", *[f"{k}={v}" for k, v in env.items()])
        kube("-n", "predictscale", "scale", "deploy/controlplane", "--replicas=1")
        kube("-n", "predictscale", "rollout", "status", "deploy/controlplane", "--timeout=120s")


def start_experiment(sc, c, dry_run=False):
    """Set the control-plane clock; returns wall_start. Retries while pod starts."""
    pf = subprocess.Popen(["kubectl", "-n", "predictscale", "port-forward", "svc/predictscale-controlplane",
                           "18080:8080"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(30):
            try:
                r = requests.post(f"{CP}/v1/experiment", timeout=3, json={
                    "sim_start_min_of_week": sc["start"], "compression": c, "dry_run": dry_run})
                if r.ok:
                    break
            except requests.RequestException:
                time.sleep(1)
        else:
            raise RuntimeError("control plane unreachable")
    finally:
        pf.terminate()
    kube("-n", "predictscale", "scale", "deploy/agent", "--replicas=1")
    kube("-n", "predictscale", "rollout", "status", "deploy/agent", "--timeout=120s")


def prom_range(q, t0, t1, step=5):
    r = requests.get(f"{PROM}/api/v1/query_range", params={"query": q, "start": t0, "end": t1, "step": step}, timeout=30).json()
    res = r["data"]["result"]
    if not res:
        return pd.Series(dtype=float)
    v = res[0]["values"]
    return pd.Series([float(x[1]) for x in v], index=[float(x[0]) for x in v])


QUERIES = {
    "ready": 'kube_deployment_status_replicas_ready{namespace="demo",deployment="webapp"}',
    "replicas": 'kube_deployment_status_replicas{namespace="demo",deployment="webapp"}',
    "hpa_min": 'kube_horizontalpodautoscaler_spec_min_replicas{namespace="demo",horizontalpodautoscaler="webapp"}',
    "hpa_desired": 'kube_horizontalpodautoscaler_status_desired_replicas{namespace="demo",horizontalpodautoscaler="webapp"}',
    "obs_rate": "sum(rate(app_requests_total[10s]))",
    "forecast_fmax": "predictscale_forecast_fmax_rps",
    "floor": "predictscale_floor_pods",
    "rolling_mape": "predictscale_rolling_mape_pct",
    "fallback": "predictscale_fallback",
    # cAdvisor needs a >= 30 s window; with 10-15 s the query was empty in the first matrix
    "cpu_cores": 'sum(rate(container_cpu_usage_seconds_total{namespace="demo",container="app"}[30s]))',
    # per-pod average: deleted pods leave stale series for a while, so a plain sum over-counts
    "mem_avg_bytes": 'avg(container_memory_working_set_bytes{namespace="demo",container="app"})',
    "restarts": 'sum(kube_pod_container_status_restarts_total{namespace="demo"})',
    "hw_selected": 'max(predictscale_selected_model{model="holt_winters"})',
}


def bin_latency(results, bin_s=5.0):
    df = pd.DataFrame(results, columns=["t", "lat", "code"])
    df["bin"] = (df.t // bin_s) * bin_s
    g = df.groupby("bin")
    out = pd.DataFrame({"n": g.size(), "errors": g.apply(lambda x: (x.code != 200).sum()),
                        "p50": g.lat.quantile(.5), "p95": g.lat.quantile(.95), "p99": g.lat.quantile(.99)})
    return out.reset_index().rename(columns={"bin": "t_wall_s"})


def save_evidence(sc, out, allr):
    """Extra evidence for Deliverable 3. Never fails a run."""
    try:
        if "table_from" in sc:   # level runs: raw latencies for exact percentiles in the table window
            allr.to_csv(out / "latency_raw.csv.gz", index=False, compression="gzip")
        if sc["mode"] == "predictive":
            for name in ("agent", "controlplane"):
                txt = kube("-n", "predictscale", "logs", f"deploy/{name}", "--tail=5000", check=False)
                (out / f"{name}.log").write_text(txt + "\n")
        if sc["mode"] in ("reactive", "predictive"):
            (out / "hpa_describe.txt").write_text(kube("-n", "demo", "describe", "hpa", "webapp", check=False) + "\n")
        (out / "pods.txt").write_text(kube("-n", "demo", "get", "pods", "-o", "wide", check=False) + "\n")
    except Exception as ex:   # evidence is optional
        print("evidence not saved:", repr(ex), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scenario", choices=SCENARIOS)
    ap.add_argument("--rep", type=int, default=1)
    ap.add_argument("--compression", type=float, default=12.0)
    ap.add_argument("--out", default=str(ROOT / "results/runs"))
    ap.add_argument("--duration-sim-min", type=float, default=None, help="shorten run (smoke tests)")
    ap.add_argument("--start-offset-min", type=float, default=0.0, help="start later in the window (smoke tests)")
    a = ap.parse_args()
    sc, c = dict(SCENARIOS[a.scenario]), a.compression
    if sc.get("disabled"):
        raise SystemExit(f"scenario {a.scenario} is disabled: {sc['disabled']}")
    sc["start"] += a.start_offset_min
    dur_sim = a.duration_sim_min or (sc["end"] - sc["start"])
    dur_wall = dur_sim * 60.0 / c
    out = Path(a.out) / f"{a.scenario}_rep{a.rep}"
    out.mkdir(parents=True, exist_ok=True)
    print(f"[{a.scenario} rep{a.rep}] {dur_sim:.0f} sim-min = {dur_wall / 60:.1f} wall-min", flush=True)

    reset_cluster(sc, c)
    if sc["mode"] == "predictive":
        start_experiment(sc, c)
    time.sleep(5)

    rate_fn = trace_rate_fn(sc["start"], c, sc.get("spike"), duration_sim_min=dur_sim + 5, seed=99 + a.rep)
    if "kill_cp_at" in sc:
        delay = (sc["kill_cp_at"] - sc["start"]) * 60.0 / c
        threading.Timer(delay, lambda: kube("-n", "predictscale", "scale", "deploy/controlplane", "--replicas=0")).start()

    wall0 = time.time()
    results = asyncio.run(run_load(URL, rate_fn, dur_wall, seed=a.rep))
    wall1 = time.time()
    time.sleep(10)   # let Prometheus catch up

    series = {k: prom_range(q, wall0 - 10, wall1 + 8) for k, q in QUERIES.items()}
    ts = pd.DataFrame(series).sort_index()
    ts.index.name = "epoch"
    ts.insert(0, "t_wall_s", ts.index - wall0)
    ts["sim_min_of_week"] = sc["start"] + ts["t_wall_s"] * c / 60.0
    ts["offered_rate"] = [rate_fn(max(t, 0)) for t in ts["t_wall_s"]]
    ts.to_csv(out / "timeseries.csv")
    lat = bin_latency(results)
    lat.to_csv(out / "latency_bins.csv", index=False)
    allr = pd.DataFrame(results, columns=["t", "lat", "code"])
    ok = allr[allr.code == 200]
    stats = dict(n=len(allr), errors=int((allr.code != 200).sum()),
                 error_pct=float(100 * (allr.code != 200).mean()),
                 p50_ok_ms=float(ok.lat.quantile(.5)), p95_ok_ms=float(ok.lat.quantile(.95)),
                 p99_ok_ms=float(ok.lat.quantile(.99)),
                 p95_all_ms=float(allr.lat.quantile(.95)), p99_all_ms=float(allr.lat.quantile(.99)))
    meta = dict(scenario=a.scenario, rep=a.rep, compression=c, sim_start=sc["start"], sim_end=sc["end"],
                duration_wall_s=wall1 - wall0, total_requests=len(results), stats=stats, spec=sc, wall0=wall0,
                git=sh("git", "rev-parse", "--short", "HEAD", check=False))
    (out / "meta.json").write_text(json.dumps(meta, indent=2, default=str))
    save_evidence(sc, out, allr)
    print(json.dumps({"p95_ms": float(np.percentile([r[1] for r in results], 95)),
                      "errors": int(sum(r[2] != 200 for r in results)), "n": len(results)}), flush=True)


if __name__ == "__main__":
    main()
