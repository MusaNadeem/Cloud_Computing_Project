"""Experiment definitions. Times are minute-of-week (Mon 00:00 = 0)."""
D = 1440
H = 60
WED, THU = 2 * D, 3 * D

HOLD_BUG = ("hold variant returns before the new target is computed, so the floor cannot rise "
            "during a burst; re-enable after the policy fix is merged")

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
    "spike_predictive_hold": dict(disabled=HOLD_BUG, mode="predictive", start=THU + 11 * H, end=THU + 13 * H,
                                  spike=(THU + 11.75 * H, 20, 3.5),
                                  cp_env={"FALLBACK_HOLD_ON_UNDERFORECAST": "true"}),
    "predictive_hold": dict(disabled=HOLD_BUG, mode="predictive", start=WED + 9 * H, end=WED + 14.5 * H,
                            cp_env={"FALLBACK_HOLD_ON_UNDERFORECAST": "true"}),
    # --- Deliverable 3, section 3.3: low / normal / peak demand (predictive policy) ---
    # 30 simulated minutes of pre-roll; the D3 table uses the last 120 minutes of each run.
    "level_low": dict(mode="predictive", start=WED + 0.5 * H, end=WED + 3 * H, table_from=WED + 1 * H),
    "level_normal": dict(mode="predictive", start=THU + 10.5 * H, end=THU + 13 * H, table_from=THU + 11 * H),
    "level_peak": dict(mode="predictive", start=WED + 9.5 * H, end=WED + 12 * H, table_from=WED + 10 * H),
    # --- live demonstration (about 6 minutes each; write to a scratch --out, not results/runs) ---
    "demo_predictive": dict(mode="predictive", start=WED + 9.5 * H, end=WED + 10.75 * H),
    "demo_reactive": dict(mode="reactive", start=WED + 9.5 * H, end=WED + 10.75 * H),
}
