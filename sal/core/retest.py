"""Engine D: price comes back to a broken level and is turned away there. Recorded only, see docs/STRATEGI.md.

The levels are those of engine B, but here they live and break on finished M5 bars. research/snr_claim.py is the
independent implementation of the same rule, and research/check_parity.py compares the two trade by trade.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from sal.core import clock
from sal.core.bars import Bar
from sal.core.engines import WARMUP_BARS, Signal
from sal.core.indicators import Atr, Ema
from sal.core.levels import (
    BREAK_BUFFER,
    MAX_STOP,
    MERGE_DISTANCE,
    MIN_STOP,
    PIVOT_WING,
    RESISTANCE,
    SUPPORT,
    SWING_LIFE,
    swings,
)

FIVE = 5 * clock.MINUTE
HISTORY = 13 * clock.DAY  # M5 bars needed before the first signal that counts: levels live 10 days, a break one
WAIT = 288  # M5 bars after the break in which the return counts, one day
TOUCH = 0.10  # x ATR H1, this close to the level is back at the level
FAILED = 0.30  # x ATR H1, a close this far back through the level ends the wait
TURNED = 0.6  # share of the bar that lies between its close and the end that pointed at the level
PADDING = 0.25  # x ATR M15, behind the wick
WIDER = 2  # the stop is this many times farther away
MAX_TREND = 1.0  # x ATR H1 between EMA50 and EMA200 of H1; farther apart is a trend, and there it does not pay


@dataclass(slots=True, eq=False)
class _Level:
    price: float
    kind: int
    until: int
    age: int = 0  # M5 bars since the break


class RetestEngine:
    """Feed finished bars in the order in which they close; M15 and H1 before the M5 bar that closes with them."""

    def __init__(self, symbol: str) -> None:
        self.symbol = symbol
        self._atr_m15, self._atr_h1 = Atr(), Atr()
        self._ema50, self._ema200 = Ema(50), Ema(200)
        self._quarters = 0
        self._hours: deque[Bar] = deque(maxlen=2 * PIVOT_WING + 1)
        self._standing: list[_Level] = []
        self._broken: list[_Level] = []
        self._waiting: list[_Level] = []  # known, but only usable from the next M5 bar on
        self._fresh: list[_Level] = []
        self._near = 0.0  # levels of one kind that are closer together are one level
        self._day: int | None = None
        self._high = self._low = 0.0

    def on_quarter(self, bar: Bar) -> None:
        self._atr_m15.update(bar)
        self._quarters += 1

    def on_hour(self, bar: Bar) -> None:
        self._atr_h1.update(bar)
        self._ema50.update(bar.close)
        self._ema200.update(bar.close)
        self._hours.append(bar)
        if self._day is not None:  # nobody knows what happened to older levels before the first M5 bar
            until = bar.time + clock.HOUR + SWING_LIFE
            self._fresh += [_Level(price, kind, until) for price, kind in swings(self._hours)]

    def on_five(self, bar: Bar) -> Signal | None:
        found = self._returns(bar)
        self._follow_day(bar)
        self._standing = [level for level in self._standing if self._holds(level, bar)]
        for new in self._waiting:
            same = [x for x in self._standing if x.kind == new.kind and abs(x.price - new.price) < self._near]
            new.until = max([new.until, *(x.until for x in same)])
            self._standing = [x for x in self._standing if x not in same]
            if self._holds(new, bar):
                self._standing.append(new)
        self._waiting, self._fresh = self._fresh, []
        self._near = MERGE_DISTANCE * self._atr_h1.value
        return self._signal(bar, found) if found else None

    def _follow_day(self, bar: Bar) -> None:
        day = clock.trading_day(bar.time)
        if day == self._day:
            self._high, self._low = max(self._high, bar.high), min(self._low, bar.low)
            return
        if self._day is not None:
            until = clock.trading_day_start(day + 1)
            yesterday = [_Level(self._low, SUPPORT, until), _Level(self._high, RESISTANCE, until)]
            self._waiting = yesterday + self._waiting
        self._day, self._high, self._low = day, bar.high, bar.low

    def _holds(self, level: _Level, bar: Bar) -> bool:
        if bar.time + FIVE > level.until:
            return False
        if (bar.close - level.price) * level.kind <= BREAK_BUFFER * self._atr_h1.value:
            return True
        self._broken.append(level)
        return False

    def _returns(self, bar: Bar) -> list[tuple[float, int, float]]:
        """(stop distance, side, level) for every broken level at which this bar was turned away."""
        m15, h1, size = self._atr_m15.value, self._atr_h1.value, max(bar.high - bar.low, 1e-12)
        found, still = [], []
        for level in self._broken:
            level.age += 1
            side = level.kind
            wick = bar.low if side > 0 else bar.high
            past, reach = (bar.close - level.price) * side, (wick - level.price) * side
            if level.age >= 2:  # the bar right after the break is still part of the break
                if past < -FAILED * h1:
                    continue
                if past > 0 and reach <= TOUCH * h1 and (bar.close - wick) * side / size >= TURNED:
                    distance = max(past - min(reach, 0.0) + PADDING * m15, MIN_STOP * m15)
                    if distance < MAX_STOP * h1:
                        found.append((distance, side, level.price))
                    continue  # only the first return counts
            if level.age < WAIT:
                still.append(level)
        self._broken = still
        return found

    def _signal(self, bar: Bar, found: list[tuple[float, int, float]]) -> Signal | None:
        gap = self._ema50.value - self._ema200.value
        conflict = len({side for _, side, _ in found}) > 1
        if conflict or abs(gap) >= MAX_TREND * self._atr_h1.value or self._quarters < WARMUP_BARS:
            return None
        distance, side, level = max(found)
        trend, closed_at = (gap > 0) - (gap < 0), bar.time + FIVE
        return Signal(
            *(self.symbol, "D", "level-retest", side, closed_at, bar.close, WIDER * distance, trend),
            detail={"level": level},
        )
