"""Real prices, pretend positions.

Quotes, bars, spreads and lot values come from a real terminal. Orders never leave this file: positions and
balance live in a small JSON file, so they survive a restart. Fills are deliberately not friendly: every entry
and exit pays the real spread plus the same slippage as the backtest.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from dataclasses import asdict, replace
from pathlib import Path

from sal.backtest.simulate import SLIPPAGE
from sal.broker.base import FILLED, REJECTED, Account, Broker, Exit, Order, Position, Quote, Result, Spec
from sal.core.bars import Bar
from sal.core.clock import MINUTE
from sal.data.minutes import Minutes

REMEMBER = 500  # finished positions kept in the file


class PaperBroker:
    def __init__(
        self, market: Broker, file: Path, balance: float = 1500.0, clock: Callable[[], float] = time.time
    ) -> None:
        self._market, self._file, self._clock = market, file, clock
        self._balance, self._next_ticket = balance, 1
        self._open: dict[int, Position] = {}
        self._checked: dict[int, int] = {}  # ticket -> minutes before this moment were searched for a stop
        self._exits: dict[int, Exit] = {}
        self._tags: dict[str, int] = {}
        if file.is_file():
            self._load(json.loads(file.read_text(encoding="utf-8")))

    def _load(self, state: dict) -> None:
        self._balance, self._next_ticket = state["balance"], state["next_ticket"]
        self._open = {p["ticket"]: Position(**p) for p in state["open"]}
        self._checked = {int(ticket): moment for ticket, moment in state["checked"].items()}
        self._exits = {int(ticket): Exit(**e) for ticket, e in state["exits"].items()}
        self._tags = state["tags"]

    def _save(self) -> None:
        for ticket in sorted(self._exits)[:-REMEMBER]:
            del self._exits[ticket]
        known = {*self._open, *self._exits}
        self._tags = {tag: ticket for tag, ticket in self._tags.items() if ticket in known}
        state = {
            **{"balance": self._balance, "next_ticket": self._next_ticket, "tags": self._tags},
            **{"open": [asdict(p) for p in self._open.values()], "checked": self._checked},
            **{"exits": {ticket: asdict(e) for ticket, e in self._exits.items()}},
        }
        self._file.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._file.with_suffix(".tmp")
        temporary.write_text(json.dumps(state), encoding="utf-8")
        os.replace(temporary, self._file)

    # --- straight from the market

    def connect(self) -> None:
        self._market.connect()

    def disconnect(self) -> None:
        self._market.disconnect()

    def spec(self, symbol: str) -> Spec:
        return self._market.spec(symbol)

    def quote(self, symbol: str) -> Quote:
        return self._market.quote(symbol)

    def bars(self, symbol: str, count: int) -> list[Bar]:
        return self._market.bars(symbol, count)

    def minutes(self, symbol: str, start: int, end: int) -> Minutes:
        return self._market.minutes(symbol, start, end)

    def loss_per_lot(self, symbol: str, side: int, entry: float, stop: float) -> float:
        return self._market.loss_per_lot(symbol, side, entry, stop)

    # --- pretend

    def account(self) -> Account:
        real = self._market.account()
        equity = self._balance + sum(p.profit for p in self.positions())
        return Account(real.login, real.server, real.currency, self._balance, equity, demo=True)

    def positions(self) -> list[Position]:
        found = []
        for p in list(self._open.values()):
            if self._stopped_in_the_past(p):
                continue
            quote = self.quote(p.symbol)
            price = quote.bid if p.side > 0 else quote.ask
            if p.stop and (price - p.stop) * p.side <= 0:
                self._finish(p, int(self._clock()), price - p.side * SLIPPAGE * quote.spread, "stop")
                continue
            found.append(replace(p, price=price, profit=self._profit(p, price)))
        return found

    def _stopped_in_the_past(self, p: Position) -> bool:
        """Finished minutes show what happened between two looks, or while the bot was off."""
        now = int(self._clock())
        start, end = self._checked[p.ticket], now - now % MINUTE
        if not p.stop or end <= start:
            return False
        m = self.minutes(p.symbol, start, end)
        for i in range(len(m)):
            spread = m.spread[i] if m.spread else 0.0
            worst, opening = (m.low[i], m.open[i]) if p.side > 0 else (m.high[i] + spread, m.open[i] + spread)
            if (worst - p.stop) * p.side <= 0:
                price = min(p.stop, opening) if p.side > 0 else max(p.stop, opening)
                self._finish(p, m.time[i], price - p.side * SLIPPAGE * spread, "stop")
                return True
        if len(m):  # the newest minute may arrive a little late, so only skip what was really seen
            self._checked[p.ticket] = m.time[-1] + MINUTE
        return False

    def _profit(self, p: Position, price: float) -> float:
        if price == p.open_price:
            return 0.0
        value = p.lots * self.loss_per_lot(p.symbol, p.side, p.open_price, price)
        return value if (price - p.open_price) * p.side > 0 else -value

    def _finish(self, p: Position, moment: int, price: float, reason: str) -> None:
        profit = self._profit(p, price)
        del self._open[p.ticket], self._checked[p.ticket]
        self._balance += profit
        self._exits[p.ticket] = Exit(moment, price, reason, profit, 0.0, p.open_price, p.open_time, p.lots)
        self._save()

    def open(self, order: Order) -> Result:
        quote, now = self.quote(order.symbol), int(self._clock())
        price = (quote.ask if order.side > 0 else quote.bid) + order.side * SLIPPAGE * quote.spread
        if (price - order.stop) * order.side <= 0:
            return Result(REJECTED, detail="stop di sisi yang salah")
        ticket, self._next_ticket = self._next_ticket, self._next_ticket + 1
        self._open[ticket] = Position(
            **{"ticket": ticket, "symbol": order.symbol, "side": order.side, "lots": order.lots, "open_time": now},
            **{"open_price": price, "stop": order.stop, "price": price, "profit": 0.0},
            **{"magic": order.magic, "tag": order.tag},
        )
        self._checked[ticket] = now - now % MINUTE + MINUTE  # the entry minute also holds prices from before the entry
        self._tags[order.tag] = ticket
        self._save()
        return Result(FILLED, ticket, price)

    def close(self, position: Position) -> Result:
        p = self._open.get(position.ticket)
        if p is None:
            return Result(REJECTED, detail="posisi sudah tertutup")
        quote = self.quote(p.symbol)
        price = (quote.bid if p.side > 0 else quote.ask) - p.side * SLIPPAGE * quote.spread
        self._finish(p, int(self._clock()), price, "time")
        return Result(FILLED, p.ticket, price)

    def set_stop(self, position: Position, stop: float) -> Result:
        if position.ticket not in self._open:
            return Result(REJECTED, detail="posisi sudah tertutup")
        self._open[position.ticket] = replace(self._open[position.ticket], stop=stop)
        self._save()
        return Result(FILLED, position.ticket)

    def find(self, tag: str, since: int) -> int | None:
        return self._tags.get(tag)

    def outcome(self, ticket: int) -> Exit | None:
        return self._exits.get(ticket)

    def cash_flows(self, since: int) -> dict[int, float]:
        return {}
