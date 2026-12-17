"""CPU and memory used by each component over a time window, from Prometheus (Deliverable 3, section 3.2).

    python -m analysis.platform_usage --start <epoch> --end <epoch>

Writes results/platform_usage.md and .csv. Requests/limits come from the live pod specs.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
PROM = "http://localhost:30090"
NS = ["demo", "predictscale", "monitoring", "kube-system"]


def series(q, start, end, step=15):
    r = requests.get(f"{PROM}/api/v1/query_range", params={"query": q, "start": start, "end": end, "step": step},
                     timeout=60).json()["data"]["result"]
    return {(x["metric"].get("namespace"), x["metric"].get("container")): [float(v[1]) for v in x["values"]] for x in r}


def specs():
    pods = json.loads(subprocess.run(["kubectl", "get", "pods", "-A", "-o", "json"], capture_output=True,
                                     text=True, check=True).stdout)["items"]
    out = {}
    for p in pods:
        ns = p["metadata"]["namespace"]
        for c in p["spec"]["containers"]:
            res = c.get("resources", {})
            out[(ns, c["name"])] = (res.get("requests", {}).get("cpu", "-"), res.get("requests", {}).get("memory", "-"),
                                    res.get("limits", {}).get("cpu", "-"), res.get("limits", {}).get("memory", "-"))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", type=float, required=True)
    ap.add_argument("--end", type=float, required=True)
    a = ap.parse_args()
    sel = '{namespace=~"%s",container!="",container!="POD"}' % "|".join(NS)
    cpu = series(f"sum by (namespace, container) (rate(container_cpu_usage_seconds_total{sel}[1m]))", a.start, a.end)
    mem = series(f"sum by (namespace, container) (container_memory_working_set_bytes{sel})", a.start, a.end)
    sp = specs()
    rows = []
    for key in sorted(set(cpu) | set(mem)):
        c, m = cpu.get(key, [0.0]), mem.get(key, [0.0])
        r = sp.get(key, ("-", "-", "-", "-"))
        rows.append({"namespace": key[0], "container": key[1], "cpu_mean_m": 1000 * sum(c) / len(c),
                     "cpu_max_m": 1000 * max(c), "mem_mean_mib": sum(m) / len(m) / 2**20,
                     "mem_max_mib": max(m) / 2**20, "cpu_request": r[0], "mem_request": r[1],
                     "cpu_limit": r[2], "mem_limit": r[3]})
    df = pd.DataFrame(rows).round(1)
    df.to_csv(ROOT / "results/platform_usage.csv", index=False)
    hours = (a.end - a.start) / 3600
    md = (f"# Resource use by component (Deliverable 3, section 3.2)\n\nPrometheus/cAdvisor, {hours:.2f} h window "
          "covering the Low/Normal/Peak runs (predictive policy active). `demo/app` totals are summed over all "
          "app pods.\n\n" + df.to_markdown(index=False) + "\n")
    (ROOT / "results/platform_usage.md").write_text(md)
    print(md)


if __name__ == "__main__":
    main()
