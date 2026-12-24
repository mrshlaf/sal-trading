"""Session clock.

Everything inside the bot is UTC epoch seconds. New York time only decides session windows,
Jakarta time is only for display.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from functools import lru_cache
from typing import NamedTuple
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")
JAKARTA = ZoneInfo("Asia/Jakarta")

MINUTE, QUARTER, HOUR, DAY = 60, 900, 3600, 86400

SESSION_OPEN = 9 * 60 + 30  # 09:30 New York
RANGE_END = 10 * 60  # opening range is 09:30-10:00
RANGE_ENTRY_END = 13 * 60  # last bar that may break the opening range opens before 13:00
MOVE_END = 15 * 60  # session-move checks stop at 15:00
FLAT = 15 * 60 + 59  # every position is closed at 15:59
ENTRY_PAUSE, ENTRY_RESUME = 15 * 60, 18 * 60 + 30  # engines B and C do not enter between 15:00 and 18:30
DAY_ROLL_HOURS = 7  # adding 7 hours turns 17:00 New York into midnight

_EPOCH = date(1970, 1, 1)


class LocalTime(NamedTuple):
    day: int  # days since 1970-01-01 on the local calendar
    minute: int  # minutes after local midnight
    weekday: int  # Monday = 0


@lru_cache(maxsize=8192)
def _new_york_offset(utc_hour: int) -> int:
    # Daylight saving always switches on a full UTC hour, so one lookup per hour is exact.
    return int(datetime.fromtimestamp(utc_hour * HOUR, NEW_YORK).utcoffset().total_seconds())


def new_york(ts: int) -> LocalTime:
    day, seconds = divmod(ts + _new_york_offset(ts // HOUR), DAY)
    return LocalTime(day, seconds // MINUTE, (day + 3) % 7)


def trading_day(ts: int) -> int:
    """Day number that rolls at 17:00 New York (04:00 or 05:00 in Jakarta)."""
    return (ts + _new_york_offset(ts // HOUR) + DAY_ROLL_HOURS * HOUR) // DAY


@lru_cache(maxsize=8192)
def at_new_york(day: int, minute: int) -> int:
    """UTC second of a New York wall clock time."""
    d = _EPOCH + timedelta(days=day)
    return int(datetime(d.year, d.month, d.day, minute // 60, minute % 60, tzinfo=NEW_YORK).timestamp())


def next_flat(ts: int) -> int:
    """The next 15:59 New York strictly after the current minute."""
    now = new_york(ts)
    return at_new_york(now.day if now.minute < FLAT else now.day + 1, FLAT)


def trading_day_start(day: int) -> int:
    """UTC second at which a trading day begins (17:00 New York on the previous calendar day)."""
    return at_new_york(day - 1, 17 * 60)


def day_label(day: int) -> date:
    return _EPOCH + timedelta(days=day)


def day_number(value: date) -> int:
    return (value - _EPOCH).days


def jakarta(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, JAKARTA)
