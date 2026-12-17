# Results

On the weekly surge, the predictive floor removed the failed requests and the capacity shortfall that the
reactive HPA had. It used about 10 % more pod-hours than reactive. The design report estimated 24 % fewer,
and that saving was **not reproduced**. When demand was not forecast, both policies failed.

All traffic is synthetic and time is compressed 12x. There are 13 runs: 3 per policy on the surge day,
2 each for the burst and failure scenarios, and 1 for the fixed reserve.

Sources: `results/summary.md` (means), `results/per_run.csv` (single runs), `results/forecast_cv_summary.csv`
(cross-validation) and `results/runs/*/` (timelines). Times are simulated unless stated otherwise.

## Comparison with the design targets

Targets are from Assignment 2, tables 17 and 18. Values are means over runs on the surge day.

| Target | Fixed (1 run) | Reactive (3 runs) | Predictive (3 runs) | Predictive meets it? |
|---|---:|---:|---:|---|
| p95 latency < 300 ms (successful requests) | 34.78 ms | 304.16 ms | 123.14 ms | Yes, in all 3 runs |
| About 0 % of time under-provisioned | 0 % | 4.74 % | 0 % | Yes, in all 3 runs |
| 24 % fewer pod-hours than reactive | 60.68 | 38.61 | 42.37 | **No: 9.7 % more** |
| At most 2 scaling reversals per hour | 0 | 0.42 | 0.48 | Yes |
| Forecast MAPE at most 15 % | – | – | 5.76 % (F_max) | Yes on the surge day, no in the burst |

"Under-provisioned" means demand was above ready pods x 35 req/s. F_max is the highest rate in the next 15
minutes, which is the value the policy engine uses. In offline cross-validation the seasonal-naive model had
a per-minute MAPE of 4.29 %.

## Surge day (Wednesday 09:00-14:30)

![Ready pods, latency and failures on the surge day, run 1 of each policy](../results/figures/fig_surge_day.png)

| Run | Failed requests | p95 | Minutes below capacity | Pod-hours |
|---|---:|---:|---:|---:|
| Reactive 1 | 1.29 % | 424.95 ms | 17 | 40.15 |
| Reactive 2 | 0.19 % | 176.65 ms | 12 | 39.62 |
| Reactive 3 | 0.94 % | 310.90 ms | 18 | 36.05 |
| Predictive 1 | 0 % | 141.69 ms | 0 | 42.77 |
| Predictive 2 | 0 % | 137.93 ms | 0 | 42.30 |
| Predictive 3 | 0 % | 89.79 ms | 0 | 42.03 |
| Fixed reserve 1 | 0 % | 34.78 ms | 0 | 60.68 |

Demand climbs from about 50 to 180 req/s between 09:54 and 10:00. The predictive floor started rising at
about 09:41-09:43, so 8 or 9 pods were ready when the surge arrived. The reactive runs had created only 3 or 4
pods by 10:00, and were below capacity for most of the time until 10:08-10:13.

The reactive mean hides a wide spread: run 2 met the 300 ms target and the other two did not.

### Why the 24 % saving did not appear

* **The floor only adds pods.** It sets the HPA's `minReplicas`, so the HPA can go above it but not below. With
  the same 50 % CPU target in both policies, the floor cannot remove pods that the HPA wants.
* **Both policies settle at the same size.** From 10:30 to 13:30 they created almost the same number of
  pod-hours: 26.8 predictive and 26.5 reactive. That plateau is most of the run, so there was little left to save.
* **Predictive pays for its lead time.** Most of the gap comes from 09:45-10:30, when predictive already has its
  pods and reactive is still catching up. Reactive is cheaper there because it is not serving the demand.

Part of the gap is also how pod-hours are counted. `pod_hours` counts *ready* pods, and the reactive runs had
many pods that existed but were not ready. Counting every *created* pod (the `replicas` column), the means are
42.63 predictive and 40.24 reactive, so predictive used 5.9 % more. The sign does not change.

Against the fixed reserve, predictive used 30 % fewer pod-hours with no failures in either case. That comparison
rests on a single fixed run.

A real saving over reactive would probably need a higher HPA CPU target, with the floor covering the surge. This
was not tested.

## Unforecast burst (Thursday, x3.5 from 11:45 to 12:05)

![Ready pods and latency during the burst, run 1 of each policy](../results/figures/fig_spike.png)

| Run | Failed requests | p95 | Minutes below capacity |
|---|---:|---:|---:|
| Reactive 1 | 20.81 % | 4299.78 ms | 51 |
| Reactive 2 | 13.93 % | 2285.19 ms | 20 |
| Predictive 1 | 8.32 % | 1517.50 ms | 14 |
| Predictive 2 | 6.50 % | 2411.62 ms | 18 |

Both policies fail here. Predictive failed fewer requests (7.41 % against 17.37 % on average), but the timelines
do not show that the forecast caused this:

* **The forecast fell at first.** It dropped from about 47 req/s to 13 (run 1) and 28 (run 2) during the burst.
  The observed rate counts served requests, so it falls when pods are overloaded.
* **The HPA reacted before the floor.** It asked for more pods 5 to 7 minutes into the burst. The floor rose after
  15 minutes in run 1 and did not rise at all in run 2.
* **Reactive run 1 was already in trouble.** The HPA had scaled down to 1 pod, too few for the normal load of about
  48 req/s, and 701 requests failed before the burst began. In the predictive runs the floor kept 3 pods.

With two runs each, the difference could be chance. We do not have a confirmed explanation for it.

### Known flaw: the fallback resets the floor when it is needed

When the rolling forecast error passes 25 %, the policy engine assumes the forecast is bad and resets the floor to
1 pod. An unexpected rise in demand also causes a high error, so the floor can disappear under load:

* **Burst run 1:** the reset came 18 minutes into the 20-minute burst, after the floor had finally reached 6.
* **Burst run 2:** the reset came 25 minutes after the burst started, which is 5 minutes after it ended.
* **Surge-day predictive run 3:** the floor dropped from 9 to 1 at about 10:10, during the surge, and recovered
  about 7 minutes later. The HPA kept enough pods running, so no requests failed.

A fix should hold the floor when demand is *above* the forecast. These results are from before any fix.

## Forecaster failure (control plane stopped at 09:30)

![Pods and HPA minimum after the control plane is stopped](../results/figures/fig_failure.png)

In both runs the HPA minimum was back at 1 within about one minute, inside the 2-minute limit. The HPA then
scaled alone: 1.07 % of requests failed on average, with 20.5 minutes below capacity. The system loses the benefit
of the forecast but keeps scaling.

The 52.4 % forecast error listed for this scenario in `summary.md` is not a model result. It compares demand
with the last forecast made before the shutdown.

## Ready pods dropping to 0

In every reactive, burst and failure run, ready pods fell to 0 for part of the overload while the pods still
existed. This makes the shortfall worse, because the remaining traffic has nowhere to go.

Our **unverified hypothesis** is that overloaded pods answer the readiness probe too slowly and are taken out of
service. The probe uses the same single-threaded process as the requests. We have not checked pod events or
probe failures, so this should not be quoted as a finding.

## Limitations

* **Synthetic traffic.** The weekly surge is built to repeat, which suits a seasonal model. Real traffic will be
  harder to forecast.
* **Compressed time.** Kubernetes control loops do not speed up with the 12x clock. HPA delay is therefore longer
  in simulated time than on a real cluster, which favours the predictive policy.
* **Few runs.** There are 1 to 3 per scenario, so we report no significance tests.
* **One reactive baseline.** Only a 50 % CPU target was tested. A lower target might avoid some of the failures,
  at a higher cost.
* **Small setup.** One stateless app, with pods of 200m CPU, on a local cluster that shares a laptop with the load
  generator.
