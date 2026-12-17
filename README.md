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
  30.7 % (fails on the weekly surge). In live runs F_max error was 5.8 %.
* Unforecast x3.5 burst (2 runs): predictive failed 7.4 % of requests vs 17.4 % for reactive, because
  the level-adjusted forecast reacts faster than the HPA, not because it predicts the burst. Both fail.
* Forecaster killed before the surge (2 runs): the floor resets within the 2-minute TTL and the HPA
  scales alone, so the forecaster is not a single point of failure (about 1 % failed requests, like reactive).

Limitations: one workload, synthetic traffic, compressed time (Kubernetes control loops do not compress),
small pods, a single fixed-reserve run, 2-3 repetitions per scenario. See `docs/architecture.md`.

## Repository map
`app/` sample app · `loadgen/` traffic + replay · `forecaster/` models + CV · `controller/` policy +
control plane · `agent/` HPA floor agent · `k8s/` manifests · `experiments/` scenarios + runner ·
`analysis/` metrics + charts · `results/` data · `docs/` guides · `tests/`

Start with `docs/how-to-run.md`. Team task list: `docs/team-tasks.md`.
