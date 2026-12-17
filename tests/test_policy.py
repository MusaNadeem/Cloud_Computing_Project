from controller.policy import PolicyConfig, PolicyEngine, required_pods

CFG = PolicyConfig()


def test_required_pods_formula():
    # 180 req/s peak: ceil(180*1.1/(35*0.75)) = ceil(7.54) = 8
    assert required_pods(180, CFG) == 8
    assert required_pods(0, CFG) == 0


def test_clamped_to_bounds():
    e = PolicyEngine(CFG)
    d = e.decide(0, 10_000, 0)
    assert d.floor <= CFG.max_replicas
    assert d.floor == min(CFG.max_replicas, CFG.min_replicas + CFG.max_step_up)
    e2 = PolicyEngine(CFG)
    assert e2.decide(0, 0.0, 0).floor == CFG.min_replicas


def test_step_up_limit():
    e = PolicyEngine(CFG)
    assert e.decide(0, 180, 0).floor == 1 + CFG.max_step_up
    assert e.decide(1, 180, 0).floor == 8


def test_scale_down_waits_for_cooldown():
    e = PolicyEngine(CFG)
    for t in range(0, 6):
        e.decide(t, 180, 0)
    assert e.floor == 8
    # demand drops; floor must hold until the cooldown window has passed
    assert e.decide(6, 20, 0).floor == 8
    assert e.decide(10, 20, 0).floor == 8
    assert e.decide(25, 20, 0).floor < 8


def test_hysteresis_ignores_single_pod_decrease():
    e = PolicyEngine(PolicyConfig(cooldown_min=0))
    e.decide(0, 180, 0)
    e.floor = 8
    d = e.decide(1, 150, 0)   # needs 7 -> only one pod fewer
    assert d.floor == 8 and d.reason == "hysteresis_hold"


def test_fallback_on_stale_data():
    e = PolicyEngine(CFG)
    e.decide(0, 180, 0)
    d = e.decide(1, 180, data_age_min=5)
    assert d.fallback and d.floor == CFG.min_replicas and d.reason == "stale_data"


def test_fallback_after_missing_forecasts():
    e = PolicyEngine(CFG)
    e.decide(0, 180, 0)
    assert not e.decide(1, None, 0).fallback          # first miss: hold
    d = e.decide(2, None, 0)                           # second miss: reset
    assert d.fallback and d.floor == CFG.min_replicas


def test_fallback_on_high_rolling_error():
    e = PolicyEngine(CFG)
    d = e.decide(0, 180, 0, rolling_mape=40)
    assert d.fallback and d.reason == "high_error"


def test_hold_variant_keeps_floor_when_demand_is_above_forecast():
    e = PolicyEngine(PolicyConfig(hold_on_underforecast=True))
    e.decide(0, 180, 0)
    d = e.decide(1, 180, 0, rolling_mape=40, underforecast=True)
    assert not d.fallback and d.reason == "high_error_hold" and d.floor == e.floor == 7


def test_hold_variant_still_resets_when_forecast_is_too_high():
    e = PolicyEngine(PolicyConfig(hold_on_underforecast=True))
    e.decide(0, 180, 0)
    d = e.decide(1, 180, 0, rolling_mape=40, underforecast=False)
    assert d.fallback and d.floor == 1


def test_default_policy_is_unchanged_by_the_variant():
    e = PolicyEngine(PolicyConfig())
    e.decide(0, 180, 0)
    assert e.decide(1, 180, 0, rolling_mape=40, underforecast=True).fallback
