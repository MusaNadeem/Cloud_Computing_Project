"""Tests for analysis/metrics.py on a small synthetic run.

At 12x compression a 5 s sample is exactly one simulated minute, so the expected
minutes and pod-hours below can be checked by hand.
"""
import json

import numpy as np
import pandas as pd
import pytest

from analysis.metrics import CAPACITY, all_runs, load_run, reversals, run_metrics


def write_run(root, demand, ready, *, name="reactive_rep1", mode="reactive", replicas=None,
              p95=None, errors=None, step_s=5.0, **columns):
    """Write meta.json, timeseries.csv and latency_bins.csv (default: one sample per simulated minute)."""
    d = root / name
    d.mkdir()
    n = len(demand)
    t = np.arange(n) * step_s
    scenario, rep = name.rsplit("_rep", 1)
    (d / "meta.json").write_text(json.dumps({
        "scenario": scenario, "rep": int(rep), "compression": 12.0,
        "duration_wall_s": float(t[-1]), "spec": {"mode": mode},
        "stats": {"n": 100, "error_pct": 2.0}}))
    pd.DataFrame({
        "t_wall_s": t, "offered_rate": demand, "ready": ready,
        "replicas": ready if replicas is None else replicas,
        "floor": np.nan, "forecast_fmax": np.nan, "fallback": np.nan, **columns,
    }).to_csv(d / "timeseries.csv", index=False)
    pd.DataFrame({"t_wall_s": t, "n": 10, "errors": errors or [0] * n,
                  "p95": p95 or [50.0] * n}).to_csv(d / "latency_bins.csv", index=False)
    return d


@pytest.mark.parametrize("values, expected", [
    ([], 0),
    ([3], 0),
    ([3, 3, 3], 0),
    ([1, 2, 2, 5], 0),            # only ever scales up
    ([1, 3, 3, 2], 1),            # the plateau between up and down is ignored
    ([1, 3, 2, 4, 4, 1], 3),      # up, down, up, down
])
def test_reversals(values, expected):
    assert reversals(pd.Series(values, dtype=float)) == expected


def test_pod_hours_sum_ready_pods_over_simulated_time(tmp_path):
    m = run_metrics(write_run(tmp_path, demand=[10] * 60, ready=[2] * 30 + [4] * 30))
    assert m["sim_hours"] == 1.0
    assert m["pod_hours"] == pytest.approx(3.0)     # 2 pods x 0.5 h + 4 pods x 0.5 h
    assert m["mean_pods"] == 3.0 and m["max_pods"] == 4.0


def test_durations_follow_the_sampling_interval(tmp_path):
    # 10 s samples are two simulated minutes each.
    m = run_metrics(write_run(tmp_path, demand=[10] * 27 + [1000] * 3, ready=[2] * 30, step_s=10.0))
    assert m["sim_hours"] == 1.0
    assert m["pod_hours"] == pytest.approx(2.0)
    assert m["under_min"] == pytest.approx(6.0)


def test_pod_hours_ignore_pods_that_are_not_ready(tmp_path):
    m = run_metrics(write_run(tmp_path, demand=[10] * 60, ready=[1] * 60, replicas=[5] * 60))
    assert m["pod_hours"] == pytest.approx(1.0)


def test_under_provisioning_counts_demand_strictly_above_capacity(tmp_path):
    two_pods = 2 * CAPACITY
    demand = [two_pods] * 5 + [two_pods + 1] * 3 + [0] * 2
    m = run_metrics(write_run(tmp_path, demand, ready=[2] * 10))
    assert m["under_min"] == pytest.approx(3.0)
    assert m["under_pct"] == pytest.approx(30.0)


def test_over_provisioning_is_measured_against_design_utilisation(tmp_path):
    # 35 req/s fits one pod at 100 % but needs ceil(35 / (35 * 0.75)) = 2 pods at 75 %.
    m = run_metrics(write_run(tmp_path, demand=[35] * 4, ready=[1, 2, 3, 5]))
    assert m["under_min"] == 0
    assert m["over_pct"] == pytest.approx(50.0)
    assert m["avg_excess_pods"] == pytest.approx((1 + 3) / 4)


def test_reversal_rate_uses_replicas_not_ready_pods(tmp_path):
    replicas = [1] * 10 + [4] * 10 + [2] * 10
    ready = [1, 0] * 15                             # flapping readiness is not a scaling decision
    m = run_metrics(write_run(tmp_path, [10] * 30, ready, replicas=replicas))
    assert m["reversals"] == 1
    assert m["reversals_per_h"] == pytest.approx(2.0)   # one reversal in half an hour


def test_slo_violation_counts_slow_or_failing_bins(tmp_path):
    m = run_metrics(write_run(tmp_path, [10] * 4, [1] * 4,
                              p95=[300.0, 301.0, 50.0, 50.0], errors=[0, 0, 1, 0]))
    assert m["slo_violation_time_pct"] == pytest.approx(50.0)   # exactly 300 ms still meets the SLO


def test_load_run_trims_warmup_and_fills_gaps(tmp_path):
    d = write_run(tmp_path, [10] * 4, [np.nan, 2, np.nan, 3])
    ts = pd.read_csv(d / "timeseries.csv")
    outside = ts.iloc[[0, 0]].assign(t_wall_s=[-5.0, 999.0], ready=99)
    pd.concat([outside, ts]).to_csv(d / "timeseries.csv", index=False)
    _, loaded, _ = load_run(d)
    assert loaded.ready.tolist() == [2, 2, 2, 3]


def test_fmax_error_compares_forecast_with_the_next_15_minutes(tmp_path):
    n = 40
    perfect = run_metrics(write_run(tmp_path, [100.0] * n, [4] * n, name="predictive_rep1",
                                    mode="predictive", floor=4, forecast_fmax=100.0, fallback=0))
    high = run_metrics(write_run(tmp_path, [100.0] * n, [4] * n, name="predictive_rep2",
                                 mode="predictive", floor=4, forecast_fmax=110.0,
                                 fallback=[1] * 10 + [0] * 30))
    assert perfect["fmax_mape_pct"] == pytest.approx(0.0)
    assert high["fmax_mape_pct"] == pytest.approx(10.0)
    assert high["fallback_time_pct"] == pytest.approx(25.0)


def test_fmax_error_looks_forward_not_backward(tmp_path):
    demand = [50.0] * 20 + [100.0] * 20
    # Perfect foresight: the maximum over the following 15 minutes.
    fmax = [max(demand[i + 1:i + 16] or [100.0]) for i in range(40)]
    m = run_metrics(write_run(tmp_path, demand, [4] * 40, name="predictive_rep1",
                              mode="predictive", floor=4, forecast_fmax=fmax, fallback=0))
    assert m["fmax_mape_pct"] == pytest.approx(0.0)


def test_forecast_metrics_are_absent_for_reactive_runs(tmp_path):
    m = run_metrics(write_run(tmp_path, [10] * 20, [1] * 20, floor=1, forecast_fmax=10.0))
    assert "fmax_mape_pct" not in m


def test_all_runs_skips_unfinished_runs(tmp_path):
    write_run(tmp_path, [10] * 4, [1] * 4, name="spike_reactive_rep2")
    (tmp_path / "fixed_rep1").mkdir()               # no meta.json: run did not finish
    df = all_runs(tmp_path)
    assert df[["scenario", "rep"]].values.tolist() == [["spike_reactive", 2]]
