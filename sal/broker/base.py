"""What the bot needs from a broker.

`mt5.py` talks to a real MetaTrader 5 terminal, `replay.py` plays recorded minutes. The bot cannot tell them
apart, which is what makes a full rehearsal on history meaningful.

Symbols are named without the broker's suffix ("BTCUSD"); each broker translates. Times are UTC seconds.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from sal.core.bars import Bar
from sal.data.minutes import Minutes

MAGIC = {"A": 262601, "B": 262602, "C": 262603}  # marks our own positions; everything else is left alone
ENGINE_OF_MAGIC = {magic: engine for engine, magic in MAGIC.items()}

FILLED, REJECTED, UNKNOWN = "filled", "rejected", "unknown"


class BrokerError(Exception):
    """The broker gave no answer. This never means "there is nothing there"."""


class SetupError(Exception):
    """The account or terminal is not what the configuration asks for. A person has to fix it."""


@dataclass(frozen=True, slots=True)
class Account:
    login: int
    server: str
    currency: str
    balance: float
    equity: float
    demo: bool
    can_trade: bool = True


@dataclass(frozen=True, slots=True)
class Spec:
    name: str  # as the broker calls it
    digits: int
    volume_min: float
    volume_step: float
    volume_max: float
    min_stop: float = 0.0  # smallest stop distance the broker accepts, in price units
    tradable: bool = True


@dataclass(frozen=True, slots=True)
class Quote:
    time: int
    bid: float
    ask: float

    @property
    def spread(self) -> float:
        return self.ask - self.bid


@dataclass(frozen=True, slots=True)
class Position:
    ticket: int
    symbol: str
    side: int
    lots: float
    open_time: int
    open_price: float
    stop: float  # 0 when missing
    price: float  # what closing now would get
    profit: float
    magic: int
    tag: str


@dataclass(frozen=True, slots=True)
class Order:
    symbol: str
    side: int
    lots: float
    stop: float
    magic: int
    tag: str  # at most 31 characters, stored by the broker as the comment


@dataclass(frozen=True, slots=True)
class Result:
    """`unknown` means the order may or may not exist. Look for the tag; never send it again blindly."""

    status: str
    ticket: int = 0
    price: float = 0.0
    detail: str = ""


@dataclass(frozen=True, slots=True)
class Exit:
    time: int
    price: float
    reason: str  # "stop", "time", "manual" or "stop-out"
    profit: float  # account currency, all costs included
    costs: float  # commission and swap inside `profit`
    entry_price: float = 0.0
    entry_time: int = 0
    lots: float = 0.0


class Broker(Protocol):
    def connect(self) -> None: ...
    def disconnect(self) -> None: ...
    def account(self) -> Account: ...
    def spec(self, symbol: str) -> Spec: ...
    def quote(self, symbol: str) -> Quote: ...
    def bars(self, symbol: str, count: int) -> list[Bar]:
        """The latest finished M15 bars, oldest first."""

    def minutes(self, symbol: str, start: int, end: int) -> Minutes:
        """M1 bars with start <= time < end, including the recorded spread."""

    def loss_per_lot(self, symbol: str, side: int, entry: float, stop: float) -> float: ...
    def positions(self) -> list[Position]:
        """Our own open positions. Raises BrokerError when the broker does not answer."""

    def open(self, order: Order) -> Result: ...
    def close(self, position: Position) -> Result: ...
    def set_stop(self, position: Position, stop: float) -> Result: ...
    def find(self, tag: str, since: int) -> int | None:
        """Ticket of the position opened with this tag, whether it is still open or not."""

    def outcome(self, ticket: int) -> Exit | None:
        """How a position ended, or None while the broker has no closing deal for it."""

    def cash_flows(self, since: int) -> dict[int, float]:
        """Deposits (+) and withdrawals (-) after `since`, by the broker's id."""
