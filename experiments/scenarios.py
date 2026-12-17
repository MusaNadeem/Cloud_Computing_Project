"""Experiment definitions. Times are minute-of-week (Mon 00:00 = 0)."""
D = 1440
H = 60
WED, THU = 2 * D, 3 * D

SCENARIOS = {
    # A. fixed over-provisioning, sized for the peak at the reactive utilisation target
    "fixed": dict(mode="fixed", replicas=11, start=WED + 9 * H, end=WED + 14.5 * H),
    # B. reactive HPA (50 % CPU target)
    "reactive": dict(mode="reactive", start=WED + 9 * H, end=WED + 14.5 * H),
    # C. predictive floor + reactive HPA
    "predictive": dict(mode="predictive", start=WED + 9 * H, end=WED + 14.5 * H),
    # D. forecast miss: unforecastable x3.5 burst on an ordinary Thursday
    "spike_reactive": dict(mode="reactive", start=THU + 11 * H, end=THU + 13 * H,
                           spike=(THU + 11.75 * H, 20, 3.5)),
    "spike_predictive": dict(mode="predictive", start=THU + 11 * H, end=THU + 13 * H,
                             spike=(THU + 11.75 * H, 20, 3.5)),
    # E. control plane killed before the surge: reactive path must still work
    "failure": dict(mode="predictive", start=WED + 9 * H, end=WED + 11.5 * H,
                    kill_cp_at=WED + 9.5 * H),
    # --- variants added after the first matrix (see docs/results.md) ---
    # F. stronger reactive baseline: 30 % CPU target instead of 50 %
    "reactive_tuned": dict(mode="reactive", hpa="k8s/hpa-reactive-tuned.yaml",
                           start=WED + 9 * H, end=WED + 14.5 * H),
    # G. fallback fix: hold the floor (do not reset it) while demand is above the forecast
    "spike_predictive_hold": dict(mode="predictive", start=THU + 11 * H, end=THU + 13 * H,
                                  spike=(THU + 11.75 * H, 20, 3.5),
                                  cp_env={"FALLBACK_HOLD_ON_UNDERFORECAST": "true"}),
    "predictive_hold": dict(mode="predictive", start=WED + 9 * H, end=WED + 14.5 * H,
                            cp_env={"FALLBACK_HOLD_ON_UNDERFORECAST": "true"}),
}
