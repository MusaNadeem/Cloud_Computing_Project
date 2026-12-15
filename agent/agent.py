"""PredictScale agent (customer side).

Reads the request rate from Prometheus, pushes it to the control plane, and
applies the returned floor to the HPA's minReplicas. If the recommendation is
missing or expired (control plane down, stale, fallback) it resets the floor to
the service minimum so the cluster behaves like a plain reactive setup.
All connections are outbound from the agent.
"""
from __future__ import annotations

import json
import os
import time

import requests
from kubernetes import client, config
from prometheus_client import Gauge, start_http_server

CP = os.getenv("CONTROL_PLANE", "http://predictscale-controlplane:8080")
PROM = os.getenv("PROMETHEUS", "http://prometheus-server.monitoring.svc")
NS = os.getenv("TARGET_NAMESPACE", "demo")
HPA = os.getenv("TARGET_HPA", "webapp")
DEPLOY = os.getenv("TARGET_DEPLOYMENT", "webapp")
SERVICE_MIN = int(os.getenv("SERVICE_MIN", "1"))
INTERVAL = float(os.getenv("PUSH_INTERVAL_S", "1"))
DRY_RUN = os.getenv("DRY_RUN", "false").lower() == "true"
QUERY = os.getenv("RATE_QUERY", 'sum(rate(app_requests_total[15s]))')

g_applied = Gauge("predictscale_agent_applied_floor", "minReplicas last written by the agent")
g_cp_ok = Gauge("predictscale_agent_controlplane_up", "1 if control plane reachable")


def log(**kw):
    print(json.dumps({"ts": round(time.time(), 2), **kw}), flush=True)


def prom_rate(sess) -> float | None:
    try:
        r = sess.get(f"{PROM}/api/v1/query", params={"query": QUERY}, timeout=2).json()
        res = r["data"]["result"]
        return float(res[0]["value"][1]) if res else 0.0
    except Exception:
        return None


def main():
    config.load_incluster_config()
    asv2 = client.AutoscalingV2Api()
    apps = client.AppsV1Api()
    sess = requests.Session()
    start_http_server(9100)
    applied = None
    while True:
        t0 = time.time()
        try:
            rate = prom_rate(sess)
            ready = apps.read_namespaced_deployment_status(DEPLOY, NS).status.ready_replicas or 0
            if rate is not None:
                sess.post(f"{CP}/v1/metrics", json={"rate": rate, "ready": ready}, timeout=2)
            rec = sess.get(f"{CP}/v1/recommendation", timeout=2).json()
            g_cp_ok.set(1)
            valid = (rec.get("floor") is not None and not rec.get("fallback")
                     and rec.get("expires_wall", 0) > time.time())
            want = int(rec["floor"]) if valid else SERVICE_MIN
            if not valid:
                reason = "fallback" if rec.get("fallback") else "expired_or_missing"
            else:
                reason = rec.get("reason")
        except Exception as ex:
            g_cp_ok.set(0)
            want, reason = SERVICE_MIN, f"controlplane_unreachable:{type(ex).__name__}"
        want = max(SERVICE_MIN, want)
        if want != applied:
            if DRY_RUN:
                log(event="dry_run_would_set", minReplicas=want, reason=reason)
            else:
                try:
                    asv2.patch_namespaced_horizontal_pod_autoscaler(
                        HPA, NS, {"spec": {"minReplicas": want}})
                    log(event="set_floor", minReplicas=want, reason=reason)
                except Exception as ex:
                    log(event="patch_failed", error=repr(ex))
                    want = applied
            applied = want
            if applied is not None:
                g_applied.set(applied)
        time.sleep(max(0, INTERVAL - (time.time() - t0)))


if __name__ == "__main__":
    main()
