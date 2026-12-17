# Team tasks and commit plan

Rules: one branch per task, small commits, open a PR into `main`, another member reviews and
merges. Commit from your own GitHub account so the history shows who did what. Only commit work you
have run and understood; each task below says how to check it.

Setup for everyone: `git clone`, follow `docs/how-to-run.md` sections 1-2 (or just the Python venv
if you only touch analysis/docs), then `git checkout -b <branch>`.

## Ali Abdullah (infrastructure, integration; owns `main`)
Already on `main`: cluster, app, agent, control plane, runner, calibration, architecture notes.
* Review and merge the PRs below; keep `docs/how-to-run.md` correct.
* `ali/stronger-baseline`: add `reactive_tuned` scenario (HPA target 30 %) to `experiments/scenarios.py`
  and run it, so the predictive result is also compared to a tighter reactive configuration.

## Musa Nadeem (forecasting and data)
1. `musa/forecaster-tests` - `tests/test_forecaster.py`
   * seasonal-naive returns the previous week exactly on a noise-free weekly signal;
   * output length equals `h`; Holt-Winters falls back gracefully on short history;
   * `forecaster.evaluate.is_surge_window` boundary cases.
   Commits: `Add seasonal-naive unit tests`, `Add Holt-Winters short-history test`.
   Check: `.venv/bin/python -m pytest -q tests`.
2. `musa/nasa-trace` - `loadgen/nasa.py` + `docs/nasa-trace.md`
   * download the NASA-HTTP trace (Internet Traffic Archive, see Assignment 1 ref. [5]), count requests
     per minute, plot daily/weekly pattern, state clearly whether it is seasonal enough;
   * if it is, add it as an optional history source next to `loadgen/traffic.py`.
   Commits: `Add NASA-HTTP loader`, `Add seasonality plot and findings`.
3. `musa/forecasting-doc` - `docs/forecasting.md`: models, rolling-origin CV method, the table in
   `results/forecast_cv_summary.csv`, why daily Holt-Winters over-forecasts the surge, SARIMA caveats
   (only 4 surge origins). Check numbers against the CSV.
4. `musa/model-tuning` (stretch) - try a Fourier-term regression or SARIMA with weekly dummies in
   `forecaster/models.py` and compare with `python -m forecaster.evaluate`.

## Omer Irfan (observability, evaluation, quality)
1. `omer/ci` - `.github/workflows/ci.yml`: Python 3.12, `pip install -r requirements.txt`,
   `ruff check --select E,F,W --ignore E501,E701,E702 .`, `pytest -q tests`. Commits: `Add CI workflow`,
   `Add CI badge to README`. Check: the Actions run is green.
2. `omer/grafana-dashboard` - `k8s/monitoring/dashboards/predictscale.json` + ConfigMap labelled
   `grafana_dashboard: "1"` (the Grafana sidecar is already enabled): demand, ready pods, HPA min,
   forecast F_max, floor, rolling MAPE, fallback, p95. Screenshot into `docs/img/`.
3. `omer/results-writeup` - `docs/results.md`: fill from `results/summary.md`, `results/per_run.csv`
   and `results/figures/`; compare with the design estimates (Assignment 2 table 17/18), state
   failures and limitations honestly.
4. `omer/unit-tests-metrics` - `tests/test_metrics.py` for `analysis/metrics.reversals`,
   under-provisioning and pod-hour calculations on a small synthetic frame.
5. `omer/cost-update` - `analysis/cost.py`: replace the assumed node-hours in Assignment 2 section 5.3
   with measured pod-hours (price per pod-hour from the report's Appendix A).

## Everyone
* Final week: proofread `README.md`, tick every NFR in `docs/results.md`, tag `v1.0`.
