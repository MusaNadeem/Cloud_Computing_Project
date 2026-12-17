# PredictScale – Predictive Autoscaling for Kubernetes Workloads

[![CI](https://github.com/nowayitsme-eng/Cloud_Computing_Project/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/nowayitsme-eng/Cloud_Computing_Project/actions/workflows/ci.yml)

SE-315 Cloud Computing, BESE-15A (Track A: Solutions for Cloud).
Ali Abdullah (501454), Musa Nadeem (501775), Omer Irfan (502830). Instructor: Ayesha Maqbool.

PredictScale forecasts request demand 15 minutes ahead with a seasonal statistical model, converts
the forecast into a pod count and raises the HPA `minReplicas` (a *predictive floor*) before a surge
arrives. The reactive HPA stays active above the floor as a safety net. This repository is the local
prototype (Deliverable 3) of the design in Assignment 2.

## Headline results (local kind cluster, synthetic traffic, 12x time compression)

Surge day, mean of 3 runs per policy (fixed reserve: 1 run). Full tables in `results/summary.md`,
per-run data in `results/per_run.csv`, figures in `results/figures/`.

| Policy | Failed requests | p95 (ok requests) | Min. below capacity | Pod-hours |
|---|---:|---:|---:|---:|
| Fixed reserve (11 pods) | 0.00 % | 35 ms | 0 | 60.7 |
| Reactive HPA (50 % CPU) | 0.81 % | 304 ms | 15.7 | 38.6 |
| Predictive floor + HPA | 0.00 % | 123 ms | 0 | 42.4 |

* Predictive removed the surge-time failures and capacity shortfall at about 10 % more pod-hours than
  reactive, and about 30 % fewer than a fixed reserve.
* **Not reproduced:** the design report's estimate that predictive uses ~24 % fewer pod-hours than
  reactive. Here reactive is cheaper only because it falls behind demand during the surge.
* Forecast error at the 15-min horizon: seasonal-naive 4.3 % MAPE, SARIMA 8.8 %, daily Holt-Winters
  30.7 %. Holt-Winters does not miss the surge, it **over-forecasts** it 3.1-4.6x: in our implementation the
  fitted daily shape never updates (gamma = 0), so the forecast divides one weekday by another. SARIMA was
  never tested at the 10:00 surge onset, so its 8.8 % does not show it can predict the surge
  (`docs/forecasting.md`). In live runs F_max error was 5.8 %.
* On the real NASA-HTTP trace (1995) the weekly seasonal-naive forecast was **worse** than simply carrying
  the last 15 minutes forward (F_max MAPE 24.3 % vs 17.6 % in July), and the trace has no repeating surge.
  The synthetic results are therefore a best case (`docs/nasa-trace.md`).
* Unforecast x3.5 burst: both policies fail. Predictive failed fewer requests in the first matrix
  (7.4 % vs 17.4 %), but the timelines do **not** show that the forecast caused this. The forecast fell during
  the burst (the served-rate signal drops when pods are overloaded), the HPA asked for more pods before the
  floor rose, and one reactive run had already scaled down to 1 pod before the burst. Reactive rep 2 was later
  found to be contaminated (leftover `minReplicas = 3`, now fixed in the runner and repeated). See `docs/results.md`.
* Known flaw: the fallback can reset the floor in the middle of a burst. A fix (hold the floor while demand is
  above the forecast) is being evaluated as a separate variant, not as a replacement of the first results.
* Reactive runs showed ready pods dropping to 0 at the surge. A teammate's rerun suggests overloaded pods time
  out on the 1 s readiness probe and then fail liveness and restart; the original runs did not record restarts,
  so this is one rerun, not a confirmed result.
* Forecaster killed before the surge (2 runs): the floor resets within the 2-minute TTL and the HPA
  scales alone, so the forecaster is not a single point of failure (about 1 % failed requests, like reactive).

Limitations: one workload, synthetic traffic, compressed time (Kubernetes control loops do not compress),
small pods, a single fixed-reserve run, 2-3 repetitions per scenario. See `docs/architecture.md`.

## Deliverable 3 evidence map

| Brief section | Where |
|---|---|
| 3.1 Working system | `docs/demo.md` (live runbook), `docs/architecture.md` (components, design differences) |
| 3.2 Deployment and resources | `docs/resources.md`, `results/platform_usage.md`, `docs/how-to-run.md` |
| 3.3 Low / Normal / Peak experiment | `results/levels_table.md`, `results/levels_per_run.csv`, `docs/elasticity.md` (write-up, to be added) |
| 3.4 Operational scenarios | `results/ops/` (rolling update, control-plane restart, node drain), `docs/operations.md` (to be added) |
| 3.5 Economics | `docs/economics.md`, `analysis/cost.py` |
| Experimental evidence | `results/` (per-run timelines, latency, agent/control-plane logs), `docs/results.md`, Grafana dashboard |
| 4 Source, configuration, deployment instructions | this repository, `k8s/`, `docs/how-to-run.md` |

## Repository map
`app/` sample app · `loadgen/` traffic + replay · `forecaster/` models + CV · `controller/` policy +
control plane · `agent/` HPA floor agent · `k8s/` manifests · `experiments/` scenarios + runner ·
`analysis/` metrics + charts · `results/` data · `docs/` guides · `tests/`

Start with `docs/how-to-run.md`. Team task list: `docs/team-tasks.md`.
