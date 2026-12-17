# Architecture of the prototype

```
 loadgen (host, open-loop Poisson, time-compressed trace)
      |  HTTP :30080
      v
 +-------------------- kind cluster (1 control-plane + 2 workers) -----------------------+
 |  demo/webapp  <--- HPA (CPU 50 %, minReplicas = floor)  <--- agent patches minReplicas |
 |      | /metrics                                                  ^   |                 |
 |      v                                                           |   | push rate       |
 |  Prometheus + kube-state-metrics  --- rate() ---> agent ---------+   v                 |
 |                                                  predictscale/controlplane             |
 |                                                  ingest -> forecast -> policy -> floor |
 +-----------------------------------------------------------------------------------------+
```

| Design component (Assignment 2) | In this repository |
|---|---|
| Sample application | `app/` FastAPI, 5 ms CPU per request, readiness delay |
| Metrics source | Prometheus + kube-state-metrics (`k8s/monitoring/`) |
| Agent (kopf operator) | `agent/agent.py` (plain Python control loop with the Kubernetes client) |
| Ingest + forecasting engine | `controller/server.py`, `forecaster/models.py` |
| Replica calculator + policy engine | `controller/policy.py` (unit-tested) |
| Reactive HPA | `k8s/hpa-reactive.yaml` (autoscaling/v2) |
| Evaluation and reporting | `experiments/`, `analysis/` |

## Deviations from the design report (and why)
* **Control plane runs in the same kind cluster**, not on AWS. The AWS deployment stays a design.
* **Agent is a plain loop, not a kopf operator**: same behaviour (outbound-only, patches `minReplicas`,
  resets the floor when the recommendation is missing, expired or in fallback), less machinery.
* **Time compression 12x.** One simulated minute = 5 s of wall time; the 15-minute horizon is 75 s,
  the 2-minute recommendation TTL is 10 s, scale-down cooldown 15 sim-min = 75 s.
  Kubernetes control loops do not compress, so the HPA sync period is set to 5 s and the CPU
  initialisation period to 10 s in `k8s/kind-config.yaml`; metrics-server cannot go below ~15 s,
  so HPA lag in simulated time is longer than on a real cluster, which favours the predictive floor.
  This is a limitation and is stated in the results.
* **Workload scaled down**: 6000 -> 180 req/s peak, pod 200m CPU, measured capacity 35 req/s/pod.
* **Traffic is synthetic** (`loadgen/traffic.py`): daily cycle, weekend dip, weekly Wednesday-10:00
  registration surge from Appendix C.2. History (seed 7) and live noise (seed 99+rep) are independent.
* **SARIMA is evaluated offline only** (8 s per fit); the live selector chooses between seasonal-naive
  and Holt-Winters by rolling F_max error.
* **Known limitation: live model selection can pick Holt-Winters.** The control plane uses whichever model
  has the lower rolling F_max error. Our Holt-Winters over-forecasts badly on some weekdays because its
  fitted daily shape never updates (`docs/forecasting.md`), so selecting it would raise the floor too high.
  It is 3-20x worse than seasonal-naive on every weekday in cross-validation, so it should rarely win,
  but the first matrix did not record the selection. From control plane 0.4 the runner records
  `predictscale_selected_model` (column `hw_selected`); behaviour is unchanged.
* **Rolling-error fallback is scored on F_max**, not per-minute values: Prometheus `rate()` lags
  the true rate by 1-3 simulated minutes, which made per-minute MAPE trip a false fallback on the
  surge ramp in a smoke test.
