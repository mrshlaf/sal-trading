"""Support and resistance levels, and the moment one of them is broken (engine B)."""

from __future__ import annotations

from collections import deque
from typing import NamedTuple

from sal.core.bars import Bar
from sal.core.clock import DAY

PIVOT_WING = 5  # an H1 swing needs five lower highs (or higher lows) on both sides
SWING_LIFE = 10 * DAY
MERGE_DISTANCE = 0.15  # x ATR H1, closer levels of the same kind are one level
BREAK_BUFFER = 0.10  # x ATR H1, how far beyond the level a close must be
STOP_PADDING = 0.25  # x ATR H1, behind the broken level
MIN_STOP = 1.5  # x ATR M15
MAX_STOP = 3.0  # x ATR H1

RESISTANCE, SUPPORT = 1, -1


class Break(NamedTuple):
    side: int  # +1 broke upwards, -1 broke downwards
    distance: float  # stop distance from the close
    level: float


class _Level:
    __slots__ = ("day", "kind", "price", "until")

    def __init__(self, price: float, kind: int, until: int = 0, day: int = -1) -> None:
        self.price, self.kind, self.until, self.day = price, kind, until, day


def swings(hours: deque[Bar]) -> list[tuple[float, int]]:
    """(price, kind) when the H1 bar in the middle stands out above or below all the others."""
    if len(hours) < hours.maxlen:
        return []
    middle = hours[PIVOT_WING]
    others = [b for i, b in enumerate(hours) if i != PIVOT_WING]
    found = []
    if all(middle.high > b.high for b in others):
        found.append((middle.high, RESISTANCE))
    if all(middle.low < b.low for b in others):
        found.append((middle.low, SUPPORT))
    return found


class LevelBook:
    """Swing highs/lows of H1 plus the previous trading day's high and low."""

    def __init__(self) -> None:
        self._levels: list[_Level] = []
        self._waiting: list[_Level] = []  # known, but only usable from the next M15 bar on
        self._fresh: list[_Level] = []
        self._hours: deque[Bar] = deque(maxlen=2 * PIVOT_WING + 1)
        self._day: int | None = None
        self._day_high = self._day_low = 0.0

    def on_hour(self, bar: Bar, closed_at: int) -> None:
        self._hours.append(bar)
        self._fresh += [_Level(price, kind, until=closed_at + SWING_LIFE) for price, kind in swings(self._hours)]

    def on_bar(
        self, bar: Bar, closed_at: int, day: int, previous_close: float | None, atr_m15: float, atr_h1: float
    ) -> Break | None:
        if day != self._day:
            if self._day is not None:
                self._waiting += [
                    _Level(self._day_high, RESISTANCE, day=day),
                    _Level(self._day_low, SUPPORT, day=day),
                ]
            self._day, self._day_high, self._day_low = day, bar.high, bar.low
        else:
            self._day_high, self._day_low = max(self._day_high, bar.high), min(self._day_low, bar.low)

        for new in self._waiting:
            self._add(new, atr_h1)
        self._waiting, self._fresh = self._fresh, []
        return self._find_break(bar.close, closed_at, day, previous_close, atr_m15, atr_h1)

    def active(self) -> list[tuple[float, int]]:
        return [(level.price, level.kind) for level in self._levels]

    def _add(self, new: _Level, atr_h1: float) -> None:
        for level in self._levels:
            if level.kind == new.kind and abs(level.price - new.price) < MERGE_DISTANCE * atr_h1:
                level.price, level.until, level.day = new.price, max(level.until, new.until), max(level.day, new.day)
                return
        self._levels.append(new)

    def _find_break(
        self, close: float, closed_at: int, day: int, previous_close: float | None, atr_m15: float, atr_h1: float
    ) -> Break | None:
        found: Break | None = None
        conflict = False
        keep: list[_Level] = []
        buffer = BREAK_BUFFER * atr_h1
        for level in self._levels:
            if closed_at > level.until and level.day != day:
                continue  # expired
            beyond = (close - level.price) * level.kind
            if beyond <= buffer:
                keep.append(level)
                continue
            # A broken level is dropped either way; it only counts if the previous close had not broken it yet.
            if previous_close is None or (previous_close - level.price) * level.kind > buffer:
                continue
            distance = max(beyond + STOP_PADDING * atr_h1, MIN_STOP * atr_m15)
            if distance >= MAX_STOP * atr_h1:
                continue
            if found is not None and found.side != level.kind:
                conflict = True
            elif found is None or distance > found.distance:
                found = Break(level.kind, distance, level.price)
        self._levels = keep
        return None if conflict else found
