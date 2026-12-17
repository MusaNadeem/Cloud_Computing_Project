# Forecasting

The forecaster predicts the request rate for the next 15 minutes, one value per minute. The policy
engine uses only the highest of those values, **F_max**, to set the pod floor, so F_max error matters
more than per-minute error.

Code: `forecaster/models.py` (models), `forecaster/evaluate.py` (cross-validation).
Data: `results/forecast_cv_summary.csv` and `results/forecast_cv_raw.csv`.

## Main findings
* **Seasonal-naive is the best of the three**: 4.29 % MAPE and 3.56 % F_max error over all origins, and
  about the same inside the surge window (4.67 %).
* **Daily Holt-Winters is not usable here**: 30.69 % MAPE overall and 193.71 % in the surge window. It
  fails by forecasting far too *much* during the surge, not by missing it.
* **SARIMA reaches 8.76 %**, but it was tested on only 4 surge-window origins and never at the surge onset.

## Models

| Model | Idea | Season | Used live |
|---|---|---|---|
| `SeasonalNaiveWeekly` | Same minutes last week, multiplied by (mean of last 15 min / same 15 min last week), ratio limited to 0.6-1.6 | 1 week | yes |
| `HoltWintersDaily` | Multiplicative Holt-Winters without trend, 5-minute buckets, 14 days of history, parameters refitted every 720 min | 1 day | yes |
| `SarimaDaily` | SARIMA (1,0,0)x(1,1,0,96), 15-minute buckets, 10 days of history | 1 day | no, offline only (about 8 s per fit) |

The live control plane picks between the first two by their recent F_max error. With too little history,
seasonal-naive (less than one week plus 15 min) and Holt-Winters (less than two days) both return the
mean of the last 15 minutes.

## Cross-validation method
We use rolling-origin cross-validation. At each origin the model sees only the data before it, forecasts
the next 15 minutes, and is scored against what actually came next.

* **Data:** 7 weeks of synthetic per-minute traffic (`loadgen/traffic.py`, seed 7). Origins lie in the last 2 weeks.
* **Origins:** every 30 min for seasonal-naive and Holt-Winters (672 each), every 240 min for SARIMA (84),
  because SARIMA is refitted at each origin.
* **Surge origins:** forecasts that start on Wednesday between 08:00 and 15:00. The surge itself starts at
  10:00, so this window also includes the hours just before and after it.
* **Scores:** MAE (req/s), MAPE, MAPE of F_max, and `under_%`, the share of origins where the
  forecast F_max is more than 10 % below the real one (the case that leaves too few pods).

Run it with `.venv/bin/python -m forecaster.evaluate --sarima`. This overwrites the two CSV files unless
`--out` is given.

## Results

| Model | Origins | n | MAE (req/s) | MAPE % | F_max MAPE % | Under % |
|---|---|---:|---:|---:|---:|---:|
| Seasonal-naive | all | 672 | 1.12 | 4.29 | 3.56 | 0.60 |
| | surge | 28 | 5.09 | 4.67 | 4.10 | 3.57 |
| | normal | 644 | 0.95 | 4.27 | 3.53 | 0.47 |
| SARIMA | all | 84 | 1.61 | 8.76 | 9.40 | 11.90 |
| | surge | 4 | 5.48 | 5.60 | 9.41 | 25.00 |
| | normal | 80 | 1.41 | 8.92 | 9.39 | 11.25 |
| Holt-Winters | all | 672 | 18.94 | 30.69 | 29.99 | 30.95 |
| | surge | 28 | 324.84 | 193.71 | 185.08 | 0.00 |
| | normal | 644 | 5.64 | 23.60 | 23.25 | 32.30 |

![Forecast cross-validation](../results/figures/fig_forecast_cv.png)

Seasonal-naive has an advantage here: the synthetic surge comes back every Wednesday at the same time and
size, which is exactly what this model assumes. On real traffic, where surges move or change size, its
error would be higher.

## Why daily Holt-Winters fails on the weekly surge
A daily season stores one 24-hour shape and applies it to every day. Our weeks contain three different
shapes: normal weekdays, the surge Wednesday and quieter weekends. One daily shape cannot describe all three.

The usual expectation is that such a model misses the surge and forecasts too little. The data shows the
opposite: inside the surge window `under_%` is 0. In the 16 origins from 10:00 to 13:30, the forecast F_max
is between 3.1 and 4.6 times the real value.

The cause is how the daily shape is built:

1. At every refit the optimiser chooses alpha = 1 and gamma = 0 (statsmodels also warns that it did not
   converge). Gamma = 0 means the daily shape is never updated. It stays equal to the first 24 hours of the
   14-day window.
2. Alpha = 1 means the level is simply the latest observation divided by its value in that shape.
3. The window slides with the origin. Its first 24 hours therefore start exactly 14 days before the forecast
   and run into the next day. The slot being forecast is at the *start* of the shape and the latest
   observation is at its *end*, one day later.

The forecast for the next bucket reduces to:

```
forecast = latest value x (value 14 days ago) / (value 13 days and 5 minutes ago)
```

The two values in the ratio come from different weekdays. During the surge the model divides a surge
Wednesday by an ordinary Thursday, so it multiplies a rate that is already high by about four. With F_max
taken over the next three buckets, this formula reproduces all 672 Holt-Winters F_max values in
`results/forecast_cv_raw.csv`.

It also explains the errors on other days:

| Forecast day | n | MAPE % | Median forecast / real F_max | Days in the ratio |
|---|---:|---:|---:|---|
| Monday | 96 | 7.47 | 0.96 | Mon / Tue, similar |
| Tuesday | 96 | 23.02 | 0.96 | Tue / Wed, far too low during surge hours only |
| Wednesday | 96 | 64.36 | 0.98 | Wed / Thu, far too high during surge hours only |
| Thursday | 96 | 7.13 | 0.95 | Thu / Fri, similar |
| Friday | 96 | 66.60 | 1.63 | Fri / Sat, too high all day |
| Saturday | 96 | 7.13 | 0.98 | Sat / Sun, similar |
| Sunday | 96 | 39.10 | 0.59 | Sun / Mon, too low all day |

So the 30.69 % describes this implementation on this traffic. It should not be read as a general result about
Holt-Winters. Averaging the starting shape over several days, or using a weekly season, would remove this
error and is worth testing.

## SARIMA caveats
* **Only 4 surge-window origins**, at 08:00 and 12:00 on two Wednesdays. The 08:00 origins are before the surge and
  the 12:00 origins are two hours into it, so **the onset at 10:00 was never tested**. The 5.60 % surge MAPE
  does not show that SARIMA can predict the surge.
* Its season is also one day, so nothing in the model points to last Wednesday. We expect it to miss the
  onset, but have not measured this.
* One of the 4 surge origins under-forecast F_max by more than 10 %, which is the whole 25 % in the table.
* It uses fewer origins than the other models, so the rows are not a like-for-like comparison. On the same 84
  origins, MAPE is 4.49 % for seasonal-naive, 8.76 % for SARIMA and 29.42 % for Holt-Winters.
* Its largest errors are at 00:00 when a weekend starts or ends (up to 73 %), again because it compares with the day before.

## Limitations
* The traffic is synthetic, and all results come from one random seed and two test weeks.
* There are only two surge events in the test period, so the 28 surge origins are not independent.
* Only a repeating surge was tested. None of these models can forecast a one-off burst.
