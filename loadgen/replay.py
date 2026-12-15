"""Open-loop (Poisson) load generator with time-compressed trace replay.

Open-loop means requests are sent on schedule regardless of how slowly the
server answers, so queueing delay shows up as latency (as for real users).
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import time
from typing import Callable

import aiohttp
import numpy as np

from loadgen.traffic import live_noise, live_rate


async def run(url: str, rate_fn: Callable[[float], float], duration_s: float,
              out_csv: str | None = None, tick: float = 0.02,
              timeout_s: float = 5.0, seed: int = 1):
    """rate_fn(elapsed_wall_s) -> req/s. Returns list of result tuples."""
    rng = np.random.default_rng(seed)
    results: list[tuple] = []
    conn = aiohttp.TCPConnector(limit=1000, limit_per_host=1000)
    to = aiohttp.ClientTimeout(total=timeout_s)
    t0 = time.perf_counter()
    async with aiohttp.ClientSession(connector=conn, timeout=to) as sess:
        async def one(sent_at: float):
            s = time.perf_counter()
            try:
                async with sess.get(url) as r:
                    await r.read()
                    code = r.status
            except Exception:
                code = 0
            results.append((sent_at, (time.perf_counter() - s) * 1000, code))

        tasks = []
        next_t = 0.0
        while True:
            now = time.perf_counter() - t0
            if now >= duration_s:
                break
            lam = max(rate_fn(now), 0.0)
            # arrivals for every tick that has elapsed (catch up if we lagged)
            while next_t <= now:
                for _ in range(rng.poisson(lam * tick)):
                    tasks.append(asyncio.create_task(one(next_t)))
                next_t += tick
            await asyncio.sleep(tick / 2)
        await asyncio.gather(*tasks, return_exceptions=True)
    if out_csv:
        with open(out_csv, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["t_wall_s", "latency_ms", "status"])
            w.writerows(sorted(results))
    return results


def trace_rate_fn(sim_start_min: float, compression: float, spike=None,
                  duration_sim_min: float = 2000, seed: int = 99):
    """Map elapsed wall seconds -> demand from the synthetic weekly trace."""
    noise = live_noise(int(duration_sim_min) + 2, seed=seed)

    def fn(wall_s: float) -> float:
        k = wall_s * compression / 60.0
        return live_rate(sim_start_min + k, spike) * noise[int(k)]
    return fn


def summarize(results, t_from=0.0, t_to=1e18):
    sel = [r for r in results if t_from <= r[0] < t_to]
    if not sel:
        return {}
    lat = np.array([r[1] for r in sel])
    ok = np.array([r[2] == 200 for r in sel])
    return {"n": len(sel), "ok_pct": 100 * ok.mean(),
            "p50": np.percentile(lat, 50), "p95": np.percentile(lat, 95),
            "p99": np.percentile(lat, 99)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="constant-rate load for calibration")
    ap.add_argument("--url", default="http://localhost:30080/work")
    ap.add_argument("--rate", type=float, required=True)
    ap.add_argument("--seconds", type=float, default=30)
    a = ap.parse_args()
    res = asyncio.run(run(a.url, lambda t: a.rate, a.seconds))
    print(summarize(res, a.seconds * 0.25))
