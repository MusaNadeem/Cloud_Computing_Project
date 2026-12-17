import numpy as np
import pytest

from forecaster.models import MIN_PER_DAY, MIN_PER_WEEK, SeasonalNaiveWeekly
from loadgen.traffic import base_rate

# Tuesday 12:00 in the third week, a normal weekday
T = 2 * MIN_PER_WEEK + MIN_PER_DAY + 720


def weekly_signal(n):
    """Noise-free demand: every week is identical."""
    return base_rate(np.arange(n))


@pytest.mark.parametrize("start", [
    T,
    2 * MIN_PER_WEEK + 2 * MIN_PER_DAY + 9 * 60 + 55,   # forecast crosses the Wednesday 10:00 surge
    3 * MIN_PER_WEEK - 5,                                # forecast crosses the week boundary
])
def test_seasonal_naive_repeats_last_week_exactly(start):
    y = weekly_signal(4 * MIN_PER_WEEK)
    f = SeasonalNaiveWeekly().forecast(y[:start], 15)
    np.testing.assert_array_equal(f, y[start - MIN_PER_WEEK:start - MIN_PER_WEEK + 15])
    np.testing.assert_array_equal(f, y[start:start + 15])


def test_seasonal_naive_scales_by_recent_level():
    y = weekly_signal(T + 15)
    y[T - 15:T] *= 1.2          # last 15 minutes run 20 % above last week
    f = SeasonalNaiveWeekly().forecast(y[:T], 15)
    np.testing.assert_allclose(f, 1.2 * y[T - MIN_PER_WEEK:T - MIN_PER_WEEK + 15])


@pytest.mark.parametrize("level, ratio", [(5.0, 1.6), (0.1, 0.6)])
def test_seasonal_naive_level_ratio_is_clipped(level, ratio):
    y = weekly_signal(T)
    y[-15:] *= level
    f = SeasonalNaiveWeekly().forecast(y, 15)
    np.testing.assert_allclose(f, ratio * y[T - MIN_PER_WEEK:T - MIN_PER_WEEK + 15])


def test_seasonal_naive_short_history_returns_recent_mean():
    # needs one week plus the 15-minute level window; one minute less falls back
    y = weekly_signal(MIN_PER_WEEK + 14)
    f = SeasonalNaiveWeekly().forecast(y, 15)
    np.testing.assert_allclose(f, np.full(15, y[-15:].mean()))


@pytest.mark.parametrize("h", [1, 15, 60])
def test_seasonal_naive_output_length(h):
    assert SeasonalNaiveWeekly().forecast(weekly_signal(T), h).shape == (h,)
    assert SeasonalNaiveWeekly().forecast(weekly_signal(100), h).shape == (h,)
