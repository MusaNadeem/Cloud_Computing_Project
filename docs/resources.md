# Resources, configuration and cost (Deliverable 3, section 3.2)

The prototype runs locally, so there is no cloud bill. Costs below price the same resources with the AWS
on-demand prices used in Assignment 2 (Appendix A; `docs/reference/assignment2_extracts.txt`).
Measured CPU and memory per component: `results/platform_usage.md`.

## Infrastructure

| Resource | Configuration | Role |
|---|---|---|
| Laptop | Apple Silicon Mac, 8 cores, 16 GB | Hosts everything, including the load generator |
| Colima VM | 4 vCPU, 8 GiB, 40 GB disk | Docker runtime (instead of Docker Desktop) |
| kind cluster | Kubernetes v1.37, 1 control-plane + 2 worker nodes (containers in the VM) | Orchestration, scheduling, HPA |
| kube-controller-manager | HPA sync 5 s, CPU initialisation 10 s (`k8s/kind-config.yaml`) | Shorter control loop for 12x time compression |
| metrics-server | 15 s resolution | CPU metrics for the HPA |
| Prometheus + kube-state-metrics | 5 s scrape, no persistence, NodePort 30090 | Metrics for the agent, runner and Grafana |
| Grafana | NodePort 30300, dashboard `k8s/monitoring/dashboards/` | Monitoring during runs and the demo |

## Workloads and their configuration

| Component | Namespace | Replicas | CPU request / limit | Memory request / limit | Scaling |
|---|---|---|---|---|---|
| Sample app (`app/`, FastAPI) | demo | 1-14 | 200m / 200m | 96Mi / 192Mi | HPA, CPU 50 % (tuned variant 30 %), min = predictive floor |
| Control plane (`controller/`) | predictscale | 1 | 100m / - | 256Mi / 512Mi | fixed |
| Agent (`agent/`) | predictscale | 1 | 50m / - | 64Mi / 256Mi | fixed |
| Load generator (`loadgen/`) | host | 1 process | - | - | open-loop Poisson |

* App capacity: 35 req/s per pod at p95 < 100 ms (`docs/calibration.md`); requests = limits so 100 % CPU
  means saturation.
* Agent RBAC: get/list/patch HPAs and get deployments in `demo` only (`k8s/predictscale.yaml`).
* Network: app on NodePort 30080; control plane ClusterIP only; agent makes outbound calls only.
* Storage: none persistent. Prometheus keeps metrics in memory; experiment data is exported to `results/`.
  The control plane keeps its state in memory (a production deployment would use RDS, Assignment 2 section 2.4);
  `results/ops/controlplane_restart` shows the consequence.

## What it would cost on AWS

| Setup | Resources | Price basis | Per hour | Per month (730 h) |
|---|---|---|---:|---:|
| This prototype as an EKS cluster | EKS control plane + 2 x m5.large workers (enough for 14 app pods at 200m: 8 pods per node) | $0.10 + 2 x $0.096 | $0.292 | $213.16 |
| PredictScale agent + control plane inside it | 150m CPU, 320 MiB requested | share of one m5.large | ~$0.009 | ~$6.6 |
| Monitoring (Prometheus, Grafana, kube-state-metrics) | ~150m CPU, ~400 MiB requested | share of one m5.large | ~$0.009 | ~$6.6 |
| Reference customer and provider deployment | see `docs/economics.md` | Assignment 2 prices | | |

The per-component shares are by requested CPU (1.6 usable vCPU per m5.large, Assignment 2 A.1); measured
use is lower (`results/platform_usage.md`). Demand-level costs (Low / Normal / Peak) are in
`results/levels_table.md`.
