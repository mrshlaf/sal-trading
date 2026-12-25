"""The daily exam: replay a finished trading day from the broker's own bars and compare it with what the bot saw."""

from __future__ import annotations

from sal.backtest.run import Trade, find_retests, find_signals, trade_signals
from sal.broker.base import Broker, BrokerError
from sal.core import clock
from sal.core.bars import Bar, merge
from sal.core.engines import HISTORY_BARS, Signal
from sal.core.retest import FIVE, HISTORY


def replay_day(broker: Broker, symbol: str, day: int, now: int) -> tuple[list[Signal], list[Trade]]:
    """Signals and trades of one trading day (17:00 to 17:00 New York) exactly as the rules prescribe.

    Every position is flat before the day ends, so days can be replayed one by one.
    """
    start, end = clock.trading_day_start(day), clock.trading_day_start(day + 1)
    signals = [s for s in find_signals(symbol, _quarters(broker, symbol, end, now)) if start < s.time <= end]
    return signals, trade_signals(signals, broker.minutes(symbol, start, end))


def replay_retests(broker: Broker, symbol: str, day: int, now: int) -> list[Trade]:
    """The same for engine D, which the running bot does not know: it needs two weeks of M1 bars."""
    start, end = clock.trading_day_start(day), clock.trading_day_start(day + 1)
    minutes = broker.minutes(symbol, start - HISTORY, end)
    if not len(minutes) or minutes.time[0] > start - HISTORY + clock.DAY:
        raise BrokerError(f"riwayat M1 {symbol} belum sampai dua minggu")
    signals = find_retests(symbol, _quarters(broker, symbol, end, now), merge(minutes.bars(), FIVE))
    return trade_signals([s for s in signals if start < s.time <= end], minutes)


def _quarters(broker: Broker, symbol: str, end: int, now: int) -> list[Bar]:
    age = max(0, now - end) // clock.QUARTER
    return [bar for bar in broker.bars(symbol, HISTORY_BARS + age) if bar.time < end]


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
