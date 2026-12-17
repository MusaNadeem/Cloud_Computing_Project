# Live demonstration runbook (Deliverable 3, section 3.1)

About 20 minutes. Everything runs on the presenter's laptop (kind cluster); see `how-to-run.md` for setup.
Times in the demo are **simulated** unless said otherwise: 5 s of wall time = 1 simulated minute (12x).

## Before the session (15 min)
```bash
colima start && kubectl get nodes                       # 3 nodes Ready
kubectl get pods -A | grep -v Running                    # nothing but the header
kubectl -n predictscale scale deploy/agent --replicas=0
open http://localhost:30300/d/predictscale               # Grafana (admin / predictscale), time range "Last 15 minutes"
.venv/bin/python -m pytest -q tests                      # all green
```
Have `results/figures/` and `results/levels_table.md` open as a fallback if anything live fails.

## 1. Architecture and components (3 min)
* Show `docs/architecture.md`: app, Prometheus, agent, control plane (forecast + policy), HPA.
* `kubectl get deploy,svc,hpa -A | grep -E "demo|predictscale|monitoring"`: what is deployed where.
* Differences from the design: control plane in-cluster instead of AWS, plain agent instead of kopf, time
  compression, SARIMA offline only (list in `docs/architecture.md`).

## 2. Predictive scaling live (6 min)
```bash
.venv/bin/python -m experiments.run demo_predictive --out /tmp/demo
```
Wednesday 09:30-10:45. Talk over the Grafana dashboard:
* ~09:40-09:45: the forecast (F_max) rises **before** demand; the floor (minReplicas) goes 3 -> 8-9.
* `kubectl -n predictscale logs deploy/agent --tail=5` shows `set_floor` events (service communication).
* 10:00: demand jumps 50 -> 180 req/s; pods are already ready; p95 stays below 300 ms, no errors.
Optional contrast (6 min): `demo_reactive` shows the same surge with the HPA alone (latency spike, failures),
or show `results/figures/fig_surge_day.png`.

## 3. Elasticity and resources (4 min)
* `results/levels_table.md`: Low / Normal / Peak table (section 3.3).
* `results/platform_usage.md` and `docs/resources.md`: what each component uses and costs (section 3.2).

## 4. Operations (4 min) - results in `results/ops/`, write-up in `docs/operations.md`
* Software update: rolling update app 0.2 -> 0.3 under load, then `kubectl rollout undo`.
  Live version (~2 min): `kubectl -n demo set image deploy/webapp app=predictscale/app:0.3`,
  `kubectl -n demo rollout status deploy/webapp`, `curl localhost:30080/version`, then
  `kubectl -n demo rollout undo deploy/webapp`.
* Failure: delete the control-plane pod; Kubernetes recreates it; the floor falls back to 1 and the HPA
  keeps serving (`kubectl -n predictscale delete pod -l app=controlplane`).
* Infrastructure change: node drain under load (recorded run).

## 5. Economics (3 min)
`docs/economics.md`: measured cost vs Assignment 2, provider break-even, and the honest result that
predictive buys reliability, not savings, against a reactive autoscaler.

## If something breaks
* App not reachable: `kubectl -n demo get pods`; `kubectl -n demo rollout restart deploy/webapp`.
* Grafana empty: check the time range; Prometheus at http://localhost:30090.
* Cluster gone: fall back to the recorded figures; do not rebuild during the demo (about 10 minutes).
