"""A broker made of recorded minutes, for tests and for rehearsing the whole bot without MetaTrader.

It fills orders with the same assumptions as `sal.backtest.simulate`, so the bot on this broker must earn
exactly what the backtest says.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace

from sal.backtest.simulate import SLIPPAGE
from sal.broker.base import FILLED, REJECTED, Account, BrokerError, Exit, Order, Position, Quote, Result, Spec
from sal.core.bars import Bar
from sal.core.clock import MINUTE, QUARTER, next_flat
from sal.data.minutes import Minutes


@dataclass(slots=True)
class _Holding:
    position: Position
    spread: float
    entered: int  # index of the entry minute


class ReplayBroker:
    def __init__(
        self,
        minutes: dict[str, Minutes],
        start: int,
        balance: float = 1500.0,
        spread_bps: float | None = 1.4,
        spec: Spec | None = None,
    ) -> None:
        self.now = start
        self._minutes = minutes
        self._quarters = {symbol: list(m.quarters()) for symbol, m in minutes.items()}
        self._quarter_ends = {symbol: [b.time + QUARTER for b in bars] for symbol, bars in self._quarters.items()}
        self._spread_bps = spread_bps
        self._spec = spec or Spec("", 2, 0.01, 0.01, 100.0)
        self._holdings: dict[int, _Holding] = {}
        self._exits: dict[int, Exit] = {}
        self._tags: dict[str, int] = {}
        self._flows: list[tuple[int, float]] = []
        self._next_ticket = 1001
        self.balance = balance
        self.online = True

    # --- time

    def advance(self, now: int) -> None:
        """Let the market move to `now` and trigger the stops on the way."""
        for holding in list(self._holdings.values()):
            self._check_stop(holding, now)
        self.now = now

    def _check_stop(self, holding: _Holding, now: int) -> None:
        p, m = holding.position, self._minutes[holding.position.symbol]
        if not p.stop:
            return
        slip = SLIPPAGE * holding.spread
        until = m.find(now - now % MINUTE)
        for i in range(max(holding.entered, m.find(self.now - self.now % MINUTE)), until):
            if p.side > 0 and m.low[i] <= p.stop:
                price = (p.stop if i == holding.entered else min(p.stop, m.open[i])) - slip
            elif p.side < 0 and m.high[i] + holding.spread >= p.stop:
                price = (p.stop if i == holding.entered else max(p.stop, m.open[i] + holding.spread)) + slip
            else:
                continue
            self._finish(p.ticket, m.time[i], price, "stop")
            return

    def _finish(self, ticket: int, time: int, price: float, reason: str) -> None:
        p = self._holdings.pop(ticket).position
        profit = (price - p.open_price) * p.side * p.lots
        self.balance += profit
        self._exits[ticket] = Exit(time, price, reason, profit, 0.0, p.open_price, p.open_time, p.lots)

    def deposit(self, amount: float) -> None:
        self.balance += amount
        self._flows.append((self.now, amount))

    # --- the Broker interface

    def _check_online(self) -> None:
        if not self.online:
            raise BrokerError("terminal tidak menjawab")

    def connect(self) -> None:
        self._check_online()

    def disconnect(self) -> None:
        pass

    def account(self) -> Account:
        self._check_online()
        open_profit = sum(p.profit for p in self.positions())
        return Account(1000001, "Replay", "USC", self.balance, self.balance + open_profit, demo=True)

    def spec(self, symbol: str) -> Spec:
        self._check_online()
        return replace(self._spec, name=symbol)

    def _index(self, symbol: str) -> int:
        i = bisect_right(self._minutes[symbol].time, self.now) - 1
        if i < 0:
            raise BrokerError(f"belum ada harga {symbol}")
        return i

    def quote(self, symbol: str) -> Quote:
        self._check_online()
        m, i = self._minutes[symbol], self._index(symbol)
        current = self.now - m.time[i] < MINUTE
        bid = m.open[i] if current else m.close[i]
        return Quote(self.now if current else m.time[i] + MINUTE, bid, bid + self._spread(symbol, i, bid))

    def _spread(self, symbol: str, i: int, price: float) -> float:
        if self._spread_bps is None:
            return self._minutes[symbol].spread[i]
        return price * self._spread_bps / 1e4

    def bars(self, symbol: str, count: int) -> list[Bar]:
        self._check_online()
        end = bisect_right(self._quarter_ends[symbol], self.now)
        return self._quarters[symbol][max(0, end - count) : end]

    def minutes(self, symbol: str, start: int, end: int) -> Minutes:
        self._check_online()
        m = self._minutes[symbol]
        a, b = m.find(start), min(m.find(end), m.find(self.now - self.now % MINUTE + 1))
        spreads = [self._spread(symbol, i, m.open[i]) for i in range(a, b)]
        return Minutes.from_bars(
            (Bar(m.time[i], m.open[i], m.high[i], m.low[i], m.close[i]) for i in range(a, b)), spreads
        )

    def loss_per_lot(self, symbol: str, side: int, entry: float, stop: float) -> float:
        self._check_online()
        return abs(entry - stop)

    def positions(self) -> list[Position]:
        self._check_online()
        found = []
        for holding in self._holdings.values():
            p, quote = holding.position, self.quote(holding.position.symbol)
            price = quote.bid if p.side > 0 else quote.bid + holding.spread
            found.append(replace(p, price=price, profit=(price - p.open_price) * p.side * p.lots))
        return found

    def open(self, order: Order) -> Result:
        self._check_online()
        quote, m = self.quote(order.symbol), self._minutes[order.symbol]
        slip = SLIPPAGE * quote.spread
        price = quote.ask + slip if order.side > 0 else quote.bid - slip
        if (price - order.stop) * order.side <= 0:
            return Result(REJECTED, detail="stop di sisi yang salah")
        ticket, self._next_ticket = self._next_ticket, self._next_ticket + 1
        position = Position(
            ticket,
            order.symbol,
            order.side,
            order.lots,
            self.now,
            price,
            order.stop,
            price,
            0.0,
            order.magic,
            order.tag,
        )
        self._holdings[ticket] = _Holding(position, quote.spread, m.find(self.now - self.now % MINUTE))
        self._tags[order.tag] = ticket
        return Result(FILLED, ticket, price)

    def close(self, position: Position) -> Result:
        self._check_online()
        holding = self._holdings.get(position.ticket)
        if holding is None:
            return Result(REJECTED, detail="posisi sudah tertutup")
        bid, slip = self.quote(position.symbol).bid, SLIPPAGE * holding.spread
        price = bid - slip if position.side > 0 else bid + holding.spread + slip
        self._finish(position.ticket, self.now, price, "time")
        return Result(FILLED, position.ticket, price)

    def set_stop(self, position: Position, stop: float) -> Result:
        self._check_online()
        holding = self._holdings.get(position.ticket)
        if holding is None:
            return Result(REJECTED, detail="posisi sudah tertutup")
        holding.position = replace(holding.position, stop=stop)
        return Result(FILLED, position.ticket)

    def find(self, tag: str, since: int) -> int | None:
        self._check_online()
        return self._tags.get(tag)

    def outcome(self, ticket: int) -> Exit | None:
        self._check_online()
        return self._exits.get(ticket)

    def cash_flows(self, since: int) -> dict[int, float]:
        self._check_online()
        return {i: amount for i, (time, amount) in enumerate(self._flows) if time >= since}


def moments(start: int, end: int) -> Iterator[int]:
    """Just after every quarter hour, and just after the minute in which positions are closed."""
    for t in range(start - start % QUARTER, end, QUARTER):
        yield t + 2
        flat = next_flat(t)
        if t < flat < t + QUARTER:
            yield flat + 1


def play(step: Callable[[], None], broker: ReplayBroker, start: int, end: int) -> None:
    """Move the market from moment to moment and let the bot take one step at each."""
    for moment in moments(start, end):
        if moment >= broker.now:
            broker.advance(moment)
            step()
