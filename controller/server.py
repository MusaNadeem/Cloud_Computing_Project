"""PredictScale control plane (prototype): ingest + forecast + policy + API.

Endpoints (agent-facing, mirrors Assignment 2 section 2.5):
  POST /v1/experiment   set the simulated clock and (re)load the history
  POST /v1/metrics      push one metric sample {rate, ready}
  GET  /v1/recommendation   latest predictive floor (with expiry)
  GET  /v1/state        debugging view; GET /metrics for Prometheus
"""
from __future__ import annotations

import asyncio
import os
import threading
import time
from collections import deque

import numpy as np
from fastapi import FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, Gauge, generate_latest
from pydantic import BaseModel

from controller.policy import PolicyConfig, PolicyEngine
from forecaster.models import HoltWintersDaily, SeasonalNaiveWeekly, MIN_PER_WEEK
from loadgen.traffic import history

H = 15
HIST_WEEKS = 6
ROLL_N = 20

app = FastAPI(title="predictscale-controlplane")

G = {n: Gauge(f"predictscale_{n}", d) for n, d in [
    ("forecast_fmax_rps", "Highest forecast request rate over the next 15 sim-min"),
    ("actual_rate_rps", "Latest observed request rate"),
    ("floor_pods", "Recommended predictive floor"),
    ("rolling_mape_pct", "Rolling MAPE of the selected model"),
    ("data_age_sim_min", "Age of newest metric sample in simulated minutes"),
    ("fallback", "1 while the policy engine is in fallback"),
    ("sim_hour_of_week", "Simulated time as hour of week"),
]}


SELECTED = Gauge("predictscale_selected_model", "1 for the model whose forecast sets the floor", ["model"])


class Experiment(BaseModel):
    wall_start: float | None = None      # epoch seconds; default = now
    sim_start_min_of_week: float         # e.g. Wed 08:30 = 2*1440 + 510
    compression: float = 12.0
    dry_run: bool = False


class Sample(BaseModel):
    rate: float
    ready: int = 0
    t: float | None = None


class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.cfg = PolicyConfig(
            capacity_per_pod=float(os.getenv("CAPACITY_PER_POD", "35")),
            max_replicas=int(os.getenv("MAX_REPLICAS", "14")),
            hold_on_underforecast=os.getenv("FALLBACK_HOLD_ON_UNDERFORECAST", "false").lower() == "true")
        self.configured = False
        self.reset_runtime()

    def reset_runtime(self):
        self.models = {"seasonal_naive": SeasonalNaiveWeekly(), "holt_winters": HoltWintersDaily()}
        self.err = {k: deque(maxlen=ROLL_N) for k in self.models}
        self.signed = {k: deque(maxlen=ROLL_N) for k in self.models}   # forecast - actual (F_max), in %
        self.pending = {k: deque() for k in self.models}
        self.engine = PolicyEngine(self.cfg)
        self.series = np.zeros(0)
        self.minute_samples: dict[int, list[float]] = {}
        self.last_sample_sim = None
        self.rec = None
        self.missed = 0
        self.selected = "seasonal_naive"
        self.log: list[dict] = []


S = State()
_hist_cache = {}


def sim_now() -> float:
    return S.sim_start_abs + (time.time() - S.wall_start) * S.compression / 60.0


@app.post("/v1/experiment")
def start_experiment(e: Experiment):
    with S.lock:
        S.reset_runtime()
        S.compression = e.compression
        S.dry_run = e.dry_run
        S.wall_start = e.wall_start or time.time()
        mow = int(e.sim_start_min_of_week)
        S.sim_start_abs = HIST_WEEKS * MIN_PER_WEEK + mow
        if "h" not in _hist_cache:
            _hist_cache["h"] = history(HIST_WEEKS + 1, seed=7)   # +1 week = "prior" part of live week
        S.series = _hist_cache["h"][:S.sim_start_abs].copy()
        S.configured = True
    return {"ok": True, "series_len": len(S.series)}


@app.post("/v1/metrics")
def push_metrics(s: Sample):
    if not S.configured:
        return {"ok": False}
    with S.lock:
        now = sim_now()
        S.minute_samples.setdefault(int(now), []).append(s.rate)
        S.last_sample_sim = now
        G["actual_rate_rps"].set(s.rate)
    return {"ok": True}


@app.get("/v1/recommendation")
def recommendation():
    return S.rec or {"floor": None, "reason": "none"}


@app.get("/v1/state")
def state():
    return {"rec": S.rec, "selected": S.selected, "err": {k: list(v)[-5:] for k, v in S.err.items()},
            "configured": S.configured}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


def _close_minutes(now):
    """Append completed simulated minutes to the series (hold last value if none)."""
    done = int(now)
    while len(S.series) < done:
        m = len(S.series)
        vals = S.minute_samples.pop(m, None)
        S.series = np.append(S.series, np.mean(vals) if vals else S.series[-1])


def _cycle():
    with S.lock:
        now = sim_now()
        _close_minutes(now)
        n = len(S.series)
        # 1. score matured forecasts
        for name, q in S.pending.items():
            while q and q[0][0] + H <= n:
                origin, pred = q.popleft()
                act = S.series[origin:origin + H]
                # Score F_max (what the replica calculator uses): robust to the
                # 1-3 minute lag of the Prometheus rate() signal during ramps.
                a_max = max(float(np.max(act)), 1.0)
                S.err[name].append(abs(float(np.max(pred)) - a_max) / a_max * 100)
                S.signed[name].append((float(np.max(pred)) - a_max) / a_max * 100)
        # 2. new forecasts
        fmax = {}
        for name, m in S.models.items():
            f = m.forecast(S.series, H)
            fmax[name] = float(np.max(f))
            S.pending[name].append((n, f))
        scored = {k: np.mean(v) for k, v in S.err.items() if len(v) >= 5}
        S.selected = min(scored, key=scored.get) if scored else "seasonal_naive"
        roll = float(np.mean(S.err[S.selected])) if len(S.err[S.selected]) >= 10 else None
        age = (now - S.last_sample_sim) if S.last_sample_sim is not None else 99.0
        under = len(S.signed[S.selected]) >= 5 and float(np.mean(list(S.signed[S.selected])[-5:])) < 0
        d = S.engine.decide(now, fmax[S.selected], age, roll, underforecast=under)
        ttl_sim = 2.0                                         # 120 s in the design
        S.rec = {"floor": d.floor, "reason": d.reason, "fallback": d.fallback,
                 "model": S.selected, "fmax": fmax[S.selected], "sim_min": now,
                 "issued_wall": time.time(),
                 "expires_wall": time.time() + ttl_sim * 60.0 / S.compression,
                 "dry_run": S.dry_run}
        for name in S.models:
            SELECTED.labels(name).set(1 if name == S.selected else 0)
        G["forecast_fmax_rps"].set(fmax[S.selected])
        G["floor_pods"].set(d.floor)
        G["fallback"].set(1 if d.fallback else 0)
        G["data_age_sim_min"].set(age)
        G["rolling_mape_pct"].set(roll if roll is not None else -1)
        G["sim_hour_of_week"].set((now % MIN_PER_WEEK) / 60.0)


async def loop():
    while True:
        period = 60.0 / S.compression if S.configured else 1.0
        await asyncio.sleep(period)
        if S.configured:
            try:
                await asyncio.to_thread(_cycle)
            except Exception as ex:   # never let the loop die
                print("cycle error", repr(ex), flush=True)


@app.on_event("startup")
async def _start():
    asyncio.create_task(loop())
