# Extra model: weekly Fourier regression

**Result:** the Fourier model has a lower per-minute error than seasonal-naive, but it forecasts too little
more often. The policy engine sizes pods from F_max, the highest forecast value, so we keep seasonal-naive live.

## Model
`FourierWeekly` in `forecaster/models.py` fits log(request rate) with sine and cosine terms of a one-week period,
by least squares on 5-minute averages of the last 4 weeks, refitted once a day. Like seasonal-naive, it scales the result by
the level of the last 15 minutes, limited to 0.6-1.6. It learns an average week, while seasonal-naive copies the last one.

We tried 42, 84, 168 and 336 harmonics with 2 and 4 weeks of history on a separate random seed (8) and chose 336 and
4 weeks. With fewer harmonics the curve is too smooth for the sudden 10:00 surge. The table below uses seed 7, which
played no part in that choice.

## Comparison
Same cross-validation as the other models (`.venv/bin/python -m forecaster.evaluate --fourier --out results/forecast_cv_fourier`).

| Model | Origins | n | MAE (req/s) | MAPE % | F_max MAPE % | Under % |
|---|---|---:|---:|---:|---:|---:|
| Seasonal-naive | all | 672 | 1.12 | 4.29 | 3.56 | 0.60 |
| | surge | 28 | 5.09 | 4.67 | 4.10 | 3.57 |
| | normal | 644 | 0.95 | 4.27 | 3.53 | 0.47 |
| Fourier | all | 672 | 0.96 | 3.44 | 3.84 | 2.83 |
| | surge | 28 | 5.96 | 5.12 | 4.60 | 14.29 |
| | normal | 644 | 0.74 | 3.37 | 3.81 | 2.33 |

`Under %` is the share of origins where F_max was forecast more than 10 % too low. 14.29 % is 4 of 28 origins.

The same comparison over all origins with other random seeds (`--seed`):

| Seed | MAPE %, naive / Fourier | F_max MAPE %, naive / Fourier | Under %, naive / Fourier |
|---:|---:|---:|---:|
| 7 | 4.29 / 3.44 | 3.56 / 3.84 | 0.60 / 2.83 |
| 9 | 4.44 / 3.50 | 3.82 / 3.72 | 1.64 / 2.53 |
| 10 | 4.23 / 3.39 | 3.48 / 3.73 | 1.64 / 2.23 |
| 11 | 4.37 / 3.40 | 3.73 / 3.76 | 1.49 / 2.98 |
| 12 | 4.38 / 3.41 | 3.63 / 3.80 | 0.89 / 2.23 |

* **Per-minute error:** Fourier is better on all five seeds, because averaging several weeks removes noise.
* **F_max error:** Fourier is slightly worse on four of the five.
* **Forecasting too little:** Fourier does so more often on all five. A likely reason is that a smooth curve leaves out the
  minute-to-minute peaks that decide the real maximum.

## Limitations
The synthetic traffic repeats exactly every week apart from noise, which suits both models. The differences are small and
were measured offline only. `FourierWeekly` is not connected to the live control plane.
