from datetime import UTC, date, datetime

import pytest
from helpers import ts

from sal.core import clock


@pytest.mark.parametrize(
    ("moment", "minute", "weekday"),
    [
        (ts(2026, 1, 5, 14, 30), 570, 0),  # winter: 09:30 is 14:30 UTC
        (ts(2026, 7, 6, 13, 30), 570, 0),  # summer: 09:30 is 13:30 UTC
        (ts(2026, 11, 2, 4, 59), 23 * 60 + 59, 6),  # still Sunday in New York
    ],
)
def test_new_york_time(moment, minute, weekday):
    assert clock.new_york(moment)[1:] == (minute, weekday)


@pytest.mark.parametrize(
    ("now", "flat"),
    [
        (ts(2026, 11, 3, 15, 0), ts(2026, 11, 3, 20, 59)),  # same day
        (ts(2026, 11, 3, 20, 59), ts(2026, 11, 4, 20, 59)),  # exactly at the close: next day
        (ts(2026, 10, 31, 21, 0), ts(2026, 11, 1, 20, 59)),  # across the end of summer time
        (ts(2026, 3, 7, 21, 0), ts(2026, 3, 8, 19, 59)),  # across the start of summer time
    ],
)
def test_next_flat(now, flat):
    assert clock.next_flat(now) == flat


def test_trading_day_rolls_at_17_new_york():
    end_of_tuesday = ts(2026, 11, 3, 22, 0)  # 17:00 in winter
    tuesday = clock.day_number(date(2026, 11, 3))
    assert clock.trading_day(end_of_tuesday - 1) == tuesday
    assert clock.trading_day(end_of_tuesday) == tuesday + 1
    assert clock.trading_day_start(tuesday + 1) == end_of_tuesday
    assert clock.trading_day(ts(2026, 7, 7, 21, 0)) == clock.trading_day(ts(2026, 7, 7, 20, 59)) + 1  # summer


def test_every_hour_of_a_year_matches_zoneinfo():
    for hour in range(ts(2026, 1, 1), ts(2027, 1, 1), 3600):
        real = datetime.fromtimestamp(hour, UTC).astimezone(clock.NEW_YORK)
        got = clock.new_york(hour)
        assert (got.minute, got.weekday) == (real.hour * 60 + real.minute, real.weekday())
        assert clock.day_label(got.day) == real.date()


def test_jakarta():
    assert f"{clock.jakarta(ts(2026, 12, 24, 14, 30)):%d %H:%M}" == "24 21:30"
