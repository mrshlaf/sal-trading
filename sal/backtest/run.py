"""Replay history through the same signal code the live bot uses.

`find_signals` + `trade_signals` is the whole backtest. The daily check of the live bot calls the same two
functions on broker data, so "what the bot did" and "what the rules say" can be compared trade by trade.
"""

from __future__ import annotations

import heapq
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from sal.backtest.simulate import STRESS, simulate
from sal.core import clock
from sal.core.bars import Bar, merge
from sal.core.engines import ENGINES, TARGETS, Signal, SignalStream, entry_problem
from sal.core.retest import FIVE, RetestEngine
from sal.data.minutes import Minutes

MAX_BAR_GAP = 5 * clock.MINUTE  # no entry when the market has not traded this soon after the signal


@dataclass(frozen=True, slots=True)
class Trade:
    symbol: str
    engine: str
    trigger: str
    side: int
    with_trend: bool
    signal_time: int
    entry_time: int
    entry_price: float
    stop: float
    distance: float
    exit_time: int
    exit_price: float
    exit_reason: str
    r: float
    r_stress: float


def find_signals(symbol: str, quarters: Iterable[Bar]) -> list[Signal]:
    stream = SignalStream(symbol)
    return [signal for bar in quarters for signal in stream.on_bar(bar)]


def find_retests(symbol: str, quarters: Sequence[Bar], fives: Iterable[Bar]) -> list[Signal]:
    """Signals of engine D. M15 bars give the averages and the swings, M5 bars what happens at the levels."""
    engine = RetestEngine(symbol)
    feeds = engine.on_quarter, engine.on_hour, engine.on_five

    def closing(order: int, bars: Iterable[Bar], length: int) -> Iterable[tuple[int, int, Bar]]:
        return ((bar.time + length, order, bar) for bar in bars)

    steps = heapq.merge(
        closing(0, quarters, clock.QUARTER),
        closing(1, merge(quarters, clock.HOUR), clock.HOUR),
        closing(2, fives, FIVE),
    )
    return [signal for _, order, bar in steps if (signal := feeds[order](bar))]


def trade_signals(
    signals: Iterable[Signal], minutes: Minutes, spread_bps: float | None = None, engines: Iterable[str] = ENGINES
) -> list[Trade]:
    """One position per engine at a time. Without `spread_bps` the recorded spread of the entry minute is used."""

    def spread(i: int) -> float:
        return minutes.spread[i] if spread_bps is None else minutes.open[i] * spread_bps / 1e4

    by_engine: dict[str, list[Signal]] = {engine: [] for engine in engines}
    for signal in signals:
        if signal.engine in by_engine:
            by_engine[signal.engine].append(signal)

    trades: list[Trade] = []
    for engine, queue in by_engine.items():
        busy_until = -1
        for s in queue:
            start = minutes.find(s.time)
            if start + 1 >= len(minutes) or minutes.time[start] - s.time > MAX_BAR_GAP:
                continue
            entry = minutes.time[start]
            if entry <= busy_until or entry_problem(engine, entry):
                continue
            end = minutes.find(clock.next_flat(entry))
            if end >= len(minutes):
                continue
            target = TARGETS.get(engine)
            out = simulate(minutes, start, end, s.side, s.distance, spread(start), target)
            late = minutes.find(clock.next_flat(minutes.time[start + 1]))
            stress = simulate(minutes, start + 1, late, s.side, s.distance, spread(start + 1) * STRESS, target)
            busy_until = minutes.time[out.index]
            trades.append(
                Trade(
                    symbol=s.symbol,
                    engine=engine,
                    trigger=s.trigger,
                    side=s.side,
                    with_trend=s.side == s.trend,
                    signal_time=s.time,
                    entry_time=entry,
                    entry_price=out.fill,
                    stop=out.stop,
                    distance=s.distance,
                    exit_time=busy_until,
                    exit_price=out.price,
                    exit_reason=out.reason,
                    r=out.r,
                    r_stress=stress.r,
                )
            )
    trades.sort(key=lambda t: (t.entry_time, t.engine))
    return trades


def backtest(symbol: str, minutes: Minutes, spread_bps: float | None = None) -> list[Trade]:
    return trade_signals(find_signals(symbol, minutes.quarters()), minutes, spread_bps)
