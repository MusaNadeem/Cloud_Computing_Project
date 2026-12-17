import numpy as np
import pytest

from forecaster.models import MIN_PER_DAY, MIN_PER_WEEK, FourierWeekly


def smooth_week(n):
    """Positive weekly signal made of low harmonics, which the model can fit exactly (in log space)."""
    a = 2 * np.pi * np.arange(n) / MIN_PER_WEEK
    return np.exp(3 + .5 * np.sin(7 * a) + .2 * np.cos(a))


def test_recovers_a_smooth_weekly_signal():
    y = smooth_week(3 * MIN_PER_WEEK)
    t = 2 * MIN_PER_WEEK + MIN_PER_DAY + 601       # not on a 5-minute bucket boundary
    f = FourierWeekly(harmonics=10).forecast(y[:t], 15)
    np.testing.assert_allclose(f, y[t:t + 15], rtol=1e-3)


@pytest.mark.parametrize("h", [1, 15])
def test_short_history_returns_recent_mean(h):
    y = smooth_week(MIN_PER_WEEK)
    np.testing.assert_allclose(FourierWeekly().forecast(y, h), np.full(h, y[-15:].mean()))
