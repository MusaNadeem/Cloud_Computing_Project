"""Replica calculator + policy engine (Assignment 2, section C.1 and FR4-FR7).

Pure logic with no I/O so it can be unit-tested. Time is simulated minutes.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field


@dataclass
class PolicyConfig:
    capacity_per_pod: float = 35.0   # c: measured sustainable req/s per pod (docs/calibration.md)
    target_util: float = 0.75        # u
    safety_margin: float = 0.10      # m
    min_replicas: int = 1            # service minimum
    max_replicas: int = 14
    max_step_up: int = 6             # largest increase of the floor per cycle
    cooldown_min: float = 15.0       # floor is held at the max target of this window (scale-down delay)
    hysteresis_pods: int = 1         # ignore decreases of this many pods or fewer
    stale_after_min: float = 3.0     # input older than this -> fallback
    missed_cycles: int = 2           # forecast missing this many cycles -> fallback
    mape_fallback: float = 25.0      # rolling MAPE above this -> fallback
    # Variant (off by default so the first experiment matrix stays reproducible): when the error is
    # high because demand is ABOVE the forecast, do not reset the floor. It may still rise, but not fall.
    hold_on_underforecast: bool = False


def required_pods(fmax: float, cfg: PolicyConfig) -> int:
    """required pods = ceil(F_max * (1 + m) / (c * u))."""
    return math.ceil(fmax * (1 + cfg.safety_margin) / (cfg.capacity_per_pod * cfg.target_util))


@dataclass
class Decision:
    floor: int
    reason: str
    fallback: bool
    raw_target: int | None = None


@dataclass
class PolicyEngine:
    cfg: PolicyConfig = field(default_factory=PolicyConfig)
    floor: int = 1
    _targets: deque = field(default_factory=deque)   # (sim_min, target)
    _missed: int = 0

    def __post_init__(self):
        self.floor = self.cfg.min_replicas

    def _fallback(self, reason: str) -> Decision:
        self.floor = self.cfg.min_replicas
        self._targets.clear()
        return Decision(self.floor, reason, True)

    def decide(self, now: float, fmax: float | None, data_age_min: float,
               rolling_mape: float | None = None, underforecast: bool = False) -> Decision:
        cfg = self.cfg
        if fmax is None:
            self._missed += 1
            if self._missed >= cfg.missed_cycles:
                return self._fallback("forecast_missing")
            return Decision(self.floor, "forecast_missing_hold", False)
        self._missed = 0
        if data_age_min > cfg.stale_after_min:
            return self._fallback("stale_data")
        hold = False
        if rolling_mape is not None and rolling_mape > cfg.mape_fallback:
            # demand above the forecast: resetting the floor would remove capacity under load
            hold = cfg.hold_on_underforecast and underforecast
            if not hold:
                return self._fallback("high_error")

        raw = required_pods(fmax, cfg)
        target = max(cfg.min_replicas, min(cfg.max_replicas, raw))
        self._targets.append((now, target))
        while self._targets and self._targets[0][0] < now - cfg.cooldown_min:
            self._targets.popleft()
        held = max(t for _, t in self._targets)       # slow scale-down
        new = held
        if new > self.floor:
            new = min(new, self.floor + cfg.max_step_up)  # step-size limit
            reason = "scale_up"
        elif hold:
            new, reason = self.floor, "high_error_hold"   # may rise (above), never falls
        elif new < self.floor:
            if self.floor - new <= cfg.hysteresis_pods:
                new, reason = self.floor, "hysteresis_hold"
            else:
                reason = "scale_down"
        else:
            reason = "hold"
        self.floor = new
        return Decision(new, reason, False, raw)
