"""The daily exam: replay a finished trading day from the broker's own bars and compare it with what the bot saw."""

from __future__ import annotations

from sal.backtest.run import Trade, find_signals, trade_signals
from sal.broker.base import Broker
from sal.core import clock
from sal.core.engines import HISTORY_BARS, Signal


def replay_day(broker: Broker, symbol: str, day: int, now: int) -> tuple[list[Signal], list[Trade]]:
    """Signals and trades of one trading day (17:00 to 17:00 New York) exactly as the rules prescribe.

    Every position is flat before the day ends, so days can be replayed one by one.
    """
    start, end = clock.trading_day_start(day), clock.trading_day_start(day + 1)
    age = max(0, now - end) // clock.QUARTER
    bars = [bar for bar in broker.bars(symbol, HISTORY_BARS + age) if bar.time < end]
    signals = [s for s in find_signals(symbol, bars) if start < s.time <= end]
    return signals, trade_signals(signals, broker.minutes(symbol, start, end))


def compare(
    replayed: list[Signal], recorded: list[dict], engines: set[str], since: int
) -> tuple[int, list[str], list[str]]:
    """(matching, missing in the bot, extra in the bot). Signals before `since` (first start of the bot) don't count."""
    expected = {(s.time, s.engine, s.trigger, s.side) for s in replayed if s.engine in engines and s.time > since}
    seen = {(s["time"], s["engine"], s["trigger"], s["side"]) for s in recorded if s["time"] > since}

    def names(keys: set) -> list[str]:
        return [
            f"{clock.jakarta(time):%Y-%m-%d %H:%M} WIB {engine} {trigger} {'beli' if side > 0 else 'jual'}"
            for time, engine, trigger, side in sorted(keys)
        ]

    return len(expected & seen), names(expected - seen), names(seen - expected)
