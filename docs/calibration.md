# Calibration (Phase 1)

Measured on the local kind cluster (Colima VM, 4 vCPU / 8 GiB; Kubernetes v1.37),
one `webapp` pod, 5 ms CPU per request, requests = limits = 200m CPU, open-loop
Poisson load from the host via NodePort 30080 (25 s per step, first 25 % dropped).

| Offered rate (req/s) | p50 (ms) | p95 (ms) | Pod CPU (m) |
|---:|---:|---:|---:|
| 10 | 7 | 21 | 34 |
| 22 | 7 | 46 | 122 |
| 34 | 12 | 82 | 131 |
| 38 | 86 | 388 | 183 |
| 42 | 114 | 367 | 197 |

* Sustainable per-pod capacity **c = 35 req/s** (p95 < 300 ms); saturation near 40 req/s.
* Design report assumed c = 100 req/s on 0.5 vCPU. The prototype pod is smaller, so the
  demand trace is scaled by `SCALE = 0.03` (6000 -> 180 req/s peak).
* Findings that changed the design: a sync (`def`) endpoint let several 5 ms bursts
  overlap in one CFS period and throttle at a 100m limit (p95 125 ms at only 8 req/s),
  so the app endpoint is `async` and the pod gets 200m. Requests are set equal to limits
  so that 100 % CPU utilisation means saturation.
* Time-to-ready is configured by `STARTUP_DELAY_S` (readiness returns 503 until then).
* metrics-server cannot go below ~15 s resolution; HPA sync period is set to 5 s via
  kube-controller-manager flags in `k8s/kind-config.yaml`.
