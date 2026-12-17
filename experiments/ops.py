"""Operational scenarios for Deliverable 3, section 3.4 (run only when no experiment is running).

    python -m experiments.ops rolling_update | controlplane_restart | node_drain

Each scenario runs open-loop load against the app, performs operations at fixed times and records, every
second, what the client saw (sent, ok, failed, latency) and what Kubernetes reported (pods, versions, floor).
Results go to results/ops/<scenario>/. Measurements come from the client and kubectl, not Prometheus, so a
monitoring pod that is moved does not lose the data.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import threading
import time

import numpy as np
import pandas as pd

from experiments.run import ROOT, URL, kube, sh, start_experiment, wait_ready
from experiments.scenarios import THU, H
from loadgen.replay import run as run_load

OUT = ROOT / "results/ops"


class Recorder:
    def __init__(self):
        self.t0 = time.time()
        self.events, self.samples = [], []
        self._stop = threading.Event()

    def event(self, what, **kw):
        self.events.append({"t": round(time.time() - self.t0, 2), "event": what, **kw})
        print(f"[{self.events[-1]['t']:7.1f}s] {what} {kw if kw else ''}", flush=True)

    def _poll(self):
        while not self._stop.is_set():
            t = time.time() - self.t0
            pods = kube("-n", "demo", "get", "pods", "-l", "app=webapp", "-o",
                        "jsonpath={range .items[*]}{.spec.containers[0].image}|{.spec.nodeName}|"
                        "{.status.containerStatuses[0].ready}|{.metadata.deletionTimestamp}{'\\n'}{end}",
                        check=False).splitlines()
            rows = [p.split("|") for p in pods if p]
            hpa_min = kube("-n", "demo", "get", "hpa", "webapp", "-o", "jsonpath={.spec.minReplicas}", check=False)
            cp = kube("-n", "predictscale", "get", "pods", "-l", "app=controlplane", "-o",
                      "jsonpath={range .items[*]}{.status.containerStatuses[0].ready}{' '}{end}", check=False)
            self.samples.append({
                "t": round(t, 2), "pods": len(rows),
                "ready": sum(r[2] == "true" and not r[3] for r in rows if len(r) >= 4),
                "images": ";".join(sorted({r[0].split(":")[-1] for r in rows if r})),
                "nodes": ";".join(sorted({r[1] for r in rows if len(r) > 1 and r[1]})),
                "hpa_min": int(hpa_min) if hpa_min.isdigit() else None,
                "controlplane_ready": "true" in cp})
            time.sleep(1.0)

    def start(self):
        threading.Thread(target=self._poll, daemon=True).start()

    def stop(self):
        self._stop.set()


def at(rec, delay, fn, label, **kw):
    """Run fn at t0 + delay in a background thread."""
    def go():
        time.sleep(max(0, delay - (time.time() - rec.t0)))
        rec.event(label, **kw)
        try:
            fn()
        except Exception as ex:
            rec.event(f"{label} failed", error=repr(ex))
    threading.Thread(target=go, daemon=True).start()


def save(name, rec, results, extra):
    out = OUT / name
    out.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(results, columns=["t", "lat", "code"])
    df["s"] = df.t.astype(int)
    g = df.groupby("s")
    per_s = pd.DataFrame({"sent": g.size(), "ok": g.code.apply(lambda c: int((c == 200).sum())),
                          "failed": g.code.apply(lambda c: int((c != 200).sum())),
                          "p50_ms": g.lat.median(), "p95_ms": g.lat.quantile(.95)}).reset_index()
    smp = pd.DataFrame(rec.samples)
    smp["s"] = smp.t.astype(int)
    tl = per_s.merge(smp.drop(columns="t").groupby("s").last().reset_index(), on="s", how="left")
    tl.to_csv(out / "timeline.csv", index=False)
    pd.DataFrame(rec.events).to_csv(out / "events.csv", index=False)
    ok = df[df.code == 200]
    summary = {"scenario": name, "requests": len(df), "failed": int((df.code != 200).sum()),
               "failed_pct": round(100 * float((df.code != 200).mean()), 3),
               "p50_ms": round(float(ok.lat.median()), 1), "p95_ms": round(float(ok.lat.quantile(.95)), 1),
               "max_1s_p95_ms": round(float(per_s.p95_ms.max()), 1), **extra,
               "git": sh("git", "rev-parse", "--short", "HEAD", check=False)}
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary), flush=True)


def window_failures(results, t_from, t_to):
    sel = [r for r in results if t_from <= r[0] < t_to]
    return {"requests": len(sel), "failed": sum(r[2] != 200 for r in sel)}


def fixed_setup(replicas):
    kube("-n", "predictscale", "scale", "deploy/agent", "--replicas=0")
    kube("-n", "predictscale", "wait", "--for=delete", "pod", "-l", "app=agent", "--timeout=90s", check=False)
    kube("-n", "demo", "delete", "hpa", "webapp", "--ignore-not-found")
    kube("-n", "demo", "scale", "deploy/webapp", f"--replicas={replicas}")
    wait_ready(replicas)


def run_with(rec, rate_fn, seconds):
    rec.start()
    try:
        return asyncio.run(run_load(URL, rate_fn, seconds, seed=11))
    finally:
        rec.stop()


def rolling_update():
    """Software update 0.2 -> 0.3 under load, then rollback, with 4 replicas (maxSurge 1, maxUnavailable 1)."""
    fixed_setup(4)
    rec, times = Recorder(), {}

    def update():
        times["update"] = time.time() - rec.t0
        kube("-n", "demo", "set", "image", "deploy/webapp", "app=predictscale/app:0.3")
        kube("-n", "demo", "rollout", "status", "deploy/webapp", "--timeout=180s")
        times["update_done"] = time.time() - rec.t0
        rec.event("rollout 0.3 complete")
        rec.event("GET /version", body=sh("curl", "-s", "-m", "3", "http://localhost:30080/version", check=False))

    def undo():
        times["undo"] = time.time() - rec.t0
        kube("-n", "demo", "rollout", "undo", "deploy/webapp")
        kube("-n", "demo", "rollout", "status", "deploy/webapp", "--timeout=180s")
        times["undo_done"] = time.time() - rec.t0
        rec.event("rollback to 0.2 complete")

    at(rec, 45, update, "start rolling update to app:0.3")
    at(rec, 150, undo, "start rollback (kubectl rollout undo)")
    res = run_with(rec, lambda t: 70.0, 240)
    extra = {"rate_rps": 70, "replicas": 4,
             "update_s": round(times.get("update_done", np.nan) - times.get("update", np.nan), 1),
             "rollback_s": round(times.get("undo_done", np.nan) - times.get("undo", np.nan), 1),
             "during_update": window_failures(res, times.get("update", 0), times.get("update_done", 0) + 5),
             "during_rollback": window_failures(res, times.get("undo", 0), times.get("undo_done", 0) + 5)}
    save("rolling_update", rec, res, extra)


def controlplane_restart():
    """Predictive mode on an ordinary Thursday; the control-plane pod is deleted and comes back."""
    sc = {"mode": "predictive", "start": THU + 10.5 * H}
    kube("-n", "predictscale", "scale", "deploy/agent", "--replicas=0")
    kube("-n", "predictscale", "wait", "--for=delete", "pod", "-l", "app=agent", "--timeout=90s", check=False)
    kube("-n", "demo", "delete", "hpa", "webapp", "--ignore-not-found")
    kube("-n", "demo", "scale", "deploy/webapp", "--replicas=3")
    wait_ready(3)
    kube("apply", "-f", str(ROOT / "k8s/hpa-reactive.yaml"))
    kube("-n", "predictscale", "set", "env", "deploy/controlplane", "FALLBACK_HOLD_ON_UNDERFORECAST=false")
    kube("-n", "predictscale", "rollout", "status", "deploy/controlplane", "--timeout=120s")
    from loadgen.replay import trace_rate_fn
    rate = trace_rate_fn(sc["start"], 12.0, None, duration_sim_min=80)
    start_experiment(sc, 12.0)
    rec, times = Recorder(), {}

    def kill():
        times["kill"] = time.time() - rec.t0
        kube("-n", "predictscale", "delete", "pod", "-l", "app=controlplane", "--wait=false")
        kube("-n", "predictscale", "rollout", "status", "deploy/controlplane", "--timeout=180s")
        times["back"] = time.time() - rec.t0
        rec.event("new control-plane pod ready (state is in memory, so it starts unconfigured)")

    def reconfigure():
        # operator re-initialises the forecaster clock, as a restart procedure would
        elapsed_sim = (time.time() - rec.t0) * 12.0 / 60.0
        start_experiment({"start": sc["start"] + elapsed_sim}, 12.0)
        times["reconfigured"] = time.time() - rec.t0
        rec.event("control plane re-initialised")

    at(rec, 90, kill, "delete control-plane pod")
    at(rec, 180, reconfigure, "re-initialise control plane")
    res = run_with(rec, rate, 330)
    extra = {"restart_to_ready_s": round(times.get("back", np.nan) - times.get("kill", np.nan), 1),
             "during_outage": window_failures(res, times.get("kill", 0), times.get("reconfigured", 0) + 30)}
    save("controlplane_restart", rec, res, extra)


def node_drain():
    """Infrastructure change: drain a worker under load (pods move), then uncordon it."""
    fixed_setup(6)
    prom_node = kube("-n", "monitoring", "get", "pods", "-l", "app.kubernetes.io/name=prometheus", "-o",
                     "jsonpath={.items[0].spec.nodeName}", check=False)
    workers = [n for n in kube("get", "nodes", "-o", "name").replace("node/", "").split() if "worker" in n]
    target = next((n for n in workers if n != prom_node), workers[-1])
    rec, times = Recorder(), {}
    rec.event("plan", drain=target, prometheus_on=prom_node)

    def drain():
        times["drain"] = time.time() - rec.t0
        kube("drain", target, "--ignore-daemonsets", "--delete-emptydir-data", "--timeout=150s", check=False)
        wait_ready(6, timeout=180)
        times["drained"] = time.time() - rec.t0
        rec.event("drain complete, 6 pods ready again")

    def uncordon():
        kube("uncordon", target)
        times["uncordon"] = time.time() - rec.t0

    at(rec, 45, drain, f"kubectl drain {target}")
    at(rec, 180, uncordon, f"kubectl uncordon {target}")
    try:
        res = run_with(rec, lambda t: 70.0, 240)
    finally:
        kube("uncordon", target, check=False)          # never leave a node cordoned
    extra = {"rate_rps": 70, "replicas": 6, "node": target,
             "drain_to_all_ready_s": round(times.get("drained", np.nan) - times.get("drain", np.nan), 1),
             "during_drain": window_failures(res, times.get("drain", 0), times.get("drained", 0) + 5)}
    save("node_drain", rec, res, extra)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("scenario", choices=["rolling_update", "controlplane_restart", "node_drain"])
    a = ap.parse_args()
    {"rolling_update": rolling_update, "controlplane_restart": controlplane_restart, "node_drain": node_drain}[a.scenario]()
