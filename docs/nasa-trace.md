# NASA-HTTP trace: is it seasonal enough to use?

**Short answer.** Yes, the trace has a clear daily and weekly pattern, and it can be used as a real-traffic check
for the forecaster. It cannot replace the synthetic traffic in our surge experiments, because it has no surge
that repeats every week. The weekly seasonal-naive model, our best on synthetic traffic, is also worse on this
trace than simply assuming that the last 15 minutes continue.

Reproduce with `.venv/bin/python -m loadgen.nasa`. It downloads about 37 MB to `data/raw/`, which is ignored by git.

## The data
All HTTP requests to the NASA Kennedy Space Center web server in July and August 1995, from the
[Internet Traffic Archive](https://ita.ee.lbl.gov/html/contrib/NASA-HTTP.html). We read only the timestamps and
count requests per minute (local time, UTC-4). The archive asks users not to analyse anything beyond general
traffic patterns.

| | July file | August file |
|---|---:|---:|
| Requests counted | 1,891,714 | 1,569,898 |
| First / last minute | 1 Jul 00:00 / 28 Jul 13:32 | 1 Aug 00:00 / 31 Aug 23:59 |
| Unreadable lines | 1 | 0 |
| Longest gap | 22 min (13 Jul 19:49) | 2,263 min (1 Aug 14:53 to 3 Aug 04:35) |

* The archive page says the July log runs to 31 July. The file ends on 28 July in the middle of a line.
* The August gap is a server shutdown for Hurricane Erin, according to the archive page. We use August only after it.

![NASA-HTTP traffic over time and by day of week](img/nasa_trace.png)

## Seasonality

| | July | August after the gap |
|---|---:|---:|
| Complete days | 27 | 28 |
| Mean requests per minute | 47.7 | 37.0 |
| Busiest / quietest hour of day | 4.0x | 4.2x |
| Weekend / weekday traffic | 0.58 | 0.55 |
| Correlation of hourly counts, 1 day apart | 0.63 | 0.72 |
| Correlation of hourly counts, 1 week apart | 0.73 | 0.86 |

* **Daily pattern:** clear, busy in the early afternoon and quiet around 04:00-05:00.
* **Weekly pattern:** clear. Weekends carry a little over half the weekday traffic, and a week-old hour is a better
  guide than a day-old one.
* **Repeating weekly surge:** none. The biggest peak is Thursday 13 July with 134,203 requests, 1.84 times the median
  weekday. The other three July Thursdays had 100,960, 66,593 and 61,680. That date matches the launch of
  space shuttle mission STS-70, a one-off event that a seasonal model cannot foresee.

## Does weekly history help the forecast?
We forecast F_max, the highest rate in the next 15 minutes, every 30 minutes after the first week. Counts are
first averaged over the previous 5 minutes to reduce noise.

| Forecast | July F_max MAPE % (n = 987) | August F_max MAPE % (n = 1,046) |
|---|---:|---:|
| Persistence: highest rate of the last 15 min | **17.57** | **25.36** |
| `SeasonalNaiveWeekly` (last week, level-adjusted) | 24.28 | 29.80 |
| Last week, not adjusted | 38.60 | 31.79 |

Weekly history does not beat persistence here. Two reasons are likely: the traffic is light (about 40 requests per
minute), so random variation is large, and the level changes from week to week. Daily change within
15 minutes is also small, which favours persistence. The ramps where a seasonal forecast should help most, such as our
synthetic Wednesday surge, do not occur in this trace.

On the synthetic traffic the same model has a 3.56 % F_max error (`results/forecast_cv_summary.csv`). The two numbers
are not directly comparable, because the traffic level, noise and scoring differ. Still, the synthetic result
should be read as a best case.

## Decision
* Keep `loadgen/traffic.py` as the source for the experiments.
* Use `loadgen.nasa.per_minute()` as an optional real series for offline forecaster tests.
* Do not claim that PredictScale was validated on real traffic. Only the forecasting model was tried on it, and it did
  not beat persistence.

## Limitations
One web server from 1995, with about four usable weeks per month. Because of the gap, the two months are scored separately.
