"""Sample application for the PredictScale experiments.

Each request to /work burns a fixed amount of CPU (WORK_MS) so that per-pod
capacity is predictable. The pod reports not-ready for STARTUP_DELAY_S seconds
after boot, which models the image-pull / init time that causes scaling lag.
"""
import os
import time

from fastapi import FastAPI, Response
from prometheus_client import (CONTENT_TYPE_LATEST, Counter, Histogram,
                               generate_latest)

WORK_MS = float(os.getenv("WORK_MS", "5"))
STARTUP_DELAY_S = float(os.getenv("STARTUP_DELAY_S", "0"))
APP_VERSION = os.getenv("APP_VERSION", "dev")
BOOT = time.monotonic()

app = FastAPI(title="predictscale-sample-app")
REQS = Counter("app_requests_total", "Requests served", ["code"])
LAT = Histogram("app_request_seconds", "Server-side request latency",
                buckets=(.005, .01, .025, .05, .1, .2, .3, .5, 1, 2, 5))


def burn(ms: float) -> None:
    end = time.perf_counter() + ms / 1000.0
    x = 0
    while time.perf_counter() < end:
        x += 1


@app.get("/work")
async def work():
    t0 = time.perf_counter()
    burn(WORK_MS)
    LAT.observe(time.perf_counter() - t0)
    REQS.labels("200").inc()
    return {"ok": True}


@app.get("/version")
def version():
    """Added in 0.3; used by the rolling-update scenario (experiments/ops.py)."""
    return {"version": APP_VERSION}


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/ready")
def ready(response: Response):
    if time.monotonic() - BOOT < STARTUP_DELAY_S:
        response.status_code = 503
        return {"ready": False}
    return {"ready": True}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
