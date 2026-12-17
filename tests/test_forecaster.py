import numpy as np
import pytest

from forecaster.evaluate import is_surge_window
from forecaster.models import MIN_PER_DAY, MIN_PER_WEEK, HoltWintersDaily, SeasonalNaiveWeekly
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


class NoFit(HoltWintersDaily):
    """Fails the test if the fallback path tries to fit parameters."""

    def _fit_params(self, y):
        raise AssertionError("must not fit on short history")


@pytest.mark.parametrize("n", [20, MIN_PER_DAY, 2 * MIN_PER_DAY - 1])
def test_holt_winters_short_history_returns_recent_mean(n):
    y = weekly_signal(n)
    f = NoFit().forecast(y, 15)
    np.testing.assert_allclose(f, np.full(15, y[-15:].mean()))


def test_holt_winters_fits_once_two_days_are_available():
    with pytest.raises(AssertionError, match="must not fit"):
        NoFit().forecast(weekly_signal(2 * MIN_PER_DAY), 15)


# 1 and 4 leftover minutes: history does not end on a 5-minute bucket boundary
@pytest.mark.parametrize("extra", [0, 1, 4])
def test_holt_winters_output_length(extra):
    y = weekly_signal(3 * MIN_PER_DAY + extra)
    model = HoltWintersDaily()
    for h in (1, 15, 60):
        f = model.forecast(y, h)
        assert f.shape == (h,)
        assert np.all(np.isfinite(f)) and np.all(f > 0)


WED = 2 * MIN_PER_DAY


@pytest.mark.parametrize("minute, expected", [
    (WED + 8 * 60 - 1, False),                  # Wed 07:59
    (WED + 8 * 60, True),                       # Wed 08:00, start is inclusive
    (WED + 10 * 60, True),                      # Wed 10:00, surge onset
    (WED + 15 * 60 - 1, True),                  # Wed 14:59
    (WED + 15 * 60, False),                     # Wed 15:00, end is exclusive
    (WED - MIN_PER_DAY + 10 * 60, False),       # Tue 10:00
    (WED + MIN_PER_DAY + 10 * 60, False),       # Thu 10:00
])
def test_is_surge_window_boundaries(minute, expected):
    assert is_surge_window(minute) is expected
    assert is_surge_window(minute + 5 * MIN_PER_WEEK) is expected   # same in any week
