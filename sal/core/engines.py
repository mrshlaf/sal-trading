"""The signal engines that trade. Input: finished M15 bars, one at a time. Output: signals.

A  New York session: break of the 09:30-10:00 range, or an unusually large move since 09:30
B  break of a support/resistance level
C  EMA9 crossing EMA21 (practice and shadow only until it has proven itself)

Engine D looks at M5, is only ever recorded, and lives in sal/core/retest.py.

docs/STRATEGI.md explains every rule in words. tests/test_backtest.py fails if a rule here changes.
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field

from sal.core import clock
from sal.core.bars import Bar
from sal.core.indicators import Atr, Ema
from sal.core.levels import BREAK_BUFFER, LevelBook

ENGINES = ("A", "B", "C", "D")
RECORD_ONLY = ("D",)  # may not send orders; the morning replay works out what it would have done
TARGETS = {"D": 0.5}  # x risk, where the profit is taken. The other engines never take it early
ENGINE_NAMES = {"A": "Sesi New York", "B": "Tembus SNR", "C": "Silang EMA", "D": "Retest SNR"}
TRIGGER_NAMES = {
    "opening-range": "tembus range pembukaan",
    "session-move": "momentum sesi",
    "level-break": "tembus level",
    "ema-cross": "EMA9 memotong EMA21",
    "level-retest": "balik ke level yang sudah tembus",
}

WARMUP_BARS = 852  # M15 bars needed before the first signal counts
HISTORY_BARS = 6000  # what a live start should load (about 62 days)
MOVE_LOOKBACK = 14  # sessions
MIN_STOP_M15, MAX_STOP_H1 = 1.0, 3.0  # engine A stop limits, in ATR
CROSS_STOP_M15 = 2.0  # engine C stop, in ATR


@dataclass(frozen=True, slots=True)
class Signal:
    symbol: str
    engine: str
    trigger: str
    side: int  # +1 buy, -1 sell
    time: int  # close time of the M15 bar, which is the moment to act
    price: float  # close of that bar (bid)
    distance: float  # stop distance in price units
    trend: int  # H1 EMA50 against EMA200, information only
    detail: dict = field(default_factory=dict, compare=False)


class SessionEngine:
    """Engine A."""

    def __init__(self) -> None:
        self._moves: dict[int, deque[float]] = defaultdict(lambda: deque(maxlen=MOVE_LOOKBACK))
        self._date: int | None = None
        self._range: list[Bar] = []
        self._open: float | None = None
        self._range_done = self._move_done = False

    def on_bar(self, bar: Bar, atr_m15: float, atr_h1: float) -> list[tuple[str, int, float, dict]]:
        ny = clock.new_york(bar.time)
        if ny.day != self._date:
            self._date, self._range, self._open = ny.day, [], None
            self._range_done = self._move_done = False
        if ny.weekday >= 5:
            return []

        def stop(distance: float) -> float:
            return min(max(distance, MIN_STOP_M15 * atr_m15), MAX_STOP_H1 * atr_h1)

        found: list[tuple[str, int, float, dict]] = []
        if ny.minute in (clock.SESSION_OPEN, clock.SESSION_OPEN + 15):
            self._range.append(bar)
        if ny.minute == clock.SESSION_OPEN:
            self._open = bar.open

        if clock.RANGE_END <= ny.minute < clock.RANGE_ENTRY_END and len(self._range) == 2 and not self._range_done:
            top, bottom = max(b.high for b in self._range), min(b.low for b in self._range)
            if bar.close > top or bar.close < bottom:
                self._range_done = True
                side = 1 if bar.close > top else -1
                distance = bar.close - bottom if side > 0 else top - bar.close
                found.append(("opening-range", side, stop(distance), {"top": top, "bottom": bottom}))

        if clock.SESSION_OPEN <= ny.minute < clock.MOVE_END and self._open is not None:
            move, past = abs(bar.close / self._open - 1), self._moves[ny.minute]
            usual = sum(past) / MOVE_LOOKBACK if len(past) == MOVE_LOOKBACK else None
            past.append(move)
            if usual is not None and not self._move_done and (ny.minute + 15) % 30 == 0:
                side = (bar.close > self._open * (1 + usual)) - (bar.close < self._open * (1 - usual))
                if side:
                    self._move_done = True
                    distance = (bar.close - self._open) * side
                    detail = {"open": self._open, "move_pct": move * 100, "usual_pct": usual * 100}
                    found.append(("session-move", side, stop(distance), detail))
        return found

    def opening_range(self) -> tuple[float | None, float | None]:
        if len(self._range) < 2:
            return None, None
        return max(b.high for b in self._range), min(b.low for b in self._range)

    def next_move_check(self, minute: int) -> tuple[int | None, float | None]:
        """The next :00 or :30 check after this New York minute, and the usual move by then."""
        check = max(minute - minute % 30 + 30, clock.RANGE_END)
        if check > clock.MOVE_END:
            return None, None
        past = self._moves[check - 15]
        return check, sum(past) / MOVE_LOOKBACK if len(past) == MOVE_LOOKBACK else None


@dataclass(frozen=True, slots=True)
class Outlook:
    """What each engine is waiting for right now. For people to read; no decision is based on it."""

    close: float
    atr_m15: float
    atr_h1: float
    trend: int
    range_top: float | None  # engine A: opening range, None before 10:00 New York
    range_bottom: float | None
    range_done: bool
    session_open: float | None  # engine A: price at 09:30 New York
    move_done: bool
    usual_move: float | None  # average move since 09:30 at the next check, as a fraction
    next_check: int | None  # minute of the New York day in which that check happens
    resistance: float | None  # engine B: the close that would break the nearest level upwards
    support: float | None
    fast: float  # engine C
    slow: float


class SignalStream:
    """All engines for one symbol. Feed finished M15 bars in order."""

    def __init__(self, symbol: str) -> None:
        self.symbol = symbol
        self.count = 0
        self.last_bar: Bar | None = None
        self.atr_m15, self.atr_h1 = Atr(), Atr()
        self._ema9, self._ema21 = Ema(9), Ema(21)
        self._ema50, self._ema200 = Ema(50), Ema(200)
        self._hour: Bar | None = None
        self._hours = 0
        self._session = SessionEngine()
        self.levels = LevelBook()

    @property
    def ready(self) -> bool:
        return self.count >= WARMUP_BARS

    @property
    def trend(self) -> int:
        if self._hours <= 201:
            return 0
        return (self._ema50.value > self._ema200.value) - (self._ema50.value < self._ema200.value)

    def on_bar(self, bar: Bar) -> list[Signal]:
        if self.last_bar is not None and bar.time <= self.last_bar.time:
            raise ValueError(f"{self.symbol}: bar {bar.time} is not newer than {self.last_bar.time}")
        closed_at = bar.time + clock.QUARTER
        previous_close = self.last_bar.close if self.last_bar else None
        fast, slow = self._ema9.value, self._ema21.value
        self.atr_m15.update(bar)
        self._ema9.update(bar.close)
        self._ema21.update(bar.close)
        self._add_to_hour(bar, closed_at)
        self.last_bar = bar
        self.count += 1
        if not self._hours:
            return []

        m15, h1 = self.atr_m15.value, self.atr_h1.value
        found: list[tuple[str, str, int, float, dict]] = []
        broken = self.levels.on_bar(bar, closed_at, clock.trading_day(bar.time), previous_close, m15, h1)
        if broken:
            found.append(("B", "level-break", broken.side, broken.distance, {"level": broken.level}))
        if fast is not None:
            side = (fast <= slow and self._ema9.value > self._ema21.value) - (
                fast >= slow and self._ema9.value < self._ema21.value
            )
            if side:
                found.append(("C", "ema-cross", side, CROSS_STOP_M15 * m15, {}))
        found += [("A", *signal) for signal in self._session.on_bar(bar, m15, h1)]
        if not self.ready:
            return []
        return [
            Signal(self.symbol, engine, trigger, side, closed_at, bar.close, distance, self.trend, detail)
            for engine, trigger, side, distance, detail in found
        ]

    def outlook(self, now: int) -> Outlook:
        today = clock.new_york(now)
        session = self._session
        fresh = session._date == today.day and today.weekday < 5
        top, bottom = session.opening_range() if fresh else (None, None)
        check, usual = session.next_move_check(today.minute) if today.weekday < 5 else (None, None)
        buffer = BREAK_BUFFER * self.atr_h1.value
        levels = self.levels.active()
        above = [price + buffer for price, kind in levels if kind > 0]
        below = [price - buffer for price, kind in levels if kind < 0]
        return Outlook(
            close=self.last_bar.close,
            atr_m15=self.atr_m15.value,
            atr_h1=self.atr_h1.value,
            trend=self.trend,
            range_top=top,
            range_bottom=bottom,
            range_done=fresh and session._range_done,
            session_open=session._open if fresh else None,
            move_done=fresh and session._move_done,
            usual_move=usual,
            next_check=check,
            resistance=min(above, default=None),
            support=max(below, default=None),
            fast=self._ema9.value,
            slow=self._ema21.value,
        )

    def _add_to_hour(self, bar: Bar, closed_at: int) -> None:
        start = bar.time - bar.time % clock.HOUR
        if self._hour is not None and self._hour.time != start:
            self._finish_hour()
        if self._hour is None:
            self._hour = Bar(start, bar.open, bar.high, bar.low, bar.close)
        else:
            h = self._hour
            self._hour = Bar(start, h.open, max(h.high, bar.high), min(h.low, bar.low), bar.close)
        if closed_at == start + clock.HOUR:
            self._finish_hour()

    def _finish_hour(self) -> None:
        hour, self._hour = self._hour, None
        self._hours += 1
        self.atr_h1.update(hour)
        self._ema50.update(hour.close)
        self._ema200.update(hour.close)
        self.levels.on_hour(hour, hour.time + clock.HOUR)


def entry_problem(engine: str, now: int) -> str | None:
    """Why this moment is not allowed for a new position, or None."""
    flat = clock.next_flat(now)
    if flat - now < 30 * clock.MINUTE:
        return "near-close"
    if engine != "A":
        if clock.new_york(flat).weekday >= 5:
            return "weekend"
        if clock.ENTRY_PAUSE <= clock.new_york(now).minute < clock.ENTRY_RESUME:
            return "between-sessions"
    return None
