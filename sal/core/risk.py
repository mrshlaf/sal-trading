"""Account protection. Every new position has to pass `entry_block`; closing is never blocked."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Limits:
    risk_per_trade: float = 0.0035  # share of equity lost when a stop is hit
    max_open_risk: float = 0.015  # all open positions together
    max_positions: int = 4
    daily_loss: float = 0.015  # no new positions for the rest of the trading day
    max_drawdown: float = 0.15  # stop entering until a person has looked at it
    max_spread_share: float = 0.08  # spread as a share of the stop distance
    max_entry_delay: int = 120  # seconds after the bar closed
    min_lot_overrun: float = 1.5


@dataclass(frozen=True, slots=True)
class AccountState:
    equity: float
    day_change: float  # return since the trading day began, deposits excluded
    drawdown: float  # distance below the highest point, deposits excluded, 0.10 = 10%
    open_risk: float  # money at risk in open positions
    open_positions: int
    paused: bool = False
    halted: bool = False


def entry_block(state: AccountState, limits: Limits, new_risk: float = 0.0) -> str | None:
    """Reason why no new position may be opened, or None."""
    if state.paused:
        return "paused"
    if state.halted or state.drawdown >= limits.max_drawdown:
        return "drawdown"
    if state.equity <= 0:
        return "no-budget"
    if state.day_change <= -limits.daily_loss:
        return "daily-loss"
    if state.open_positions >= limits.max_positions:
        return "max-positions"
    if state.open_risk + new_risk > limits.max_open_risk * state.equity * (1 + 1e-9):
        return "open-risk"
    return None


@dataclass(slots=True)
class Performance:
    """Return of the account without the effect of deposits and withdrawals.

    Works like fund units: a deposit buys units at the current value, so it changes the number of units and
    not the value of one unit.
    """

    units: float
    peak: float
    day: int
    day_value: float

    @classmethod
    def start(cls, equity: float, day: int) -> Performance:
        return cls(units=equity / 100, peak=100.0, day=day, day_value=100.0)

    def value(self, equity: float) -> float:
        return equity / self.units

    def update(self, equity: float, day: int, flow: float = 0.0) -> float:
        """Record the equity. `flow` is money deposited (+) or withdrawn (-) since the previous update."""
        if flow:
            before = max(equity - flow, 1e-9) / self.units
            self.units = max(self.units + flow / before, 1e-9)
        value = self.value(equity)
        if day != self.day:
            self.day, self.day_value = day, value
        self.peak = max(self.peak, value)
        return value

    def day_change(self, equity: float) -> float:
        return self.value(equity) / self.day_value - 1

    def drawdown(self, equity: float) -> float:
        return max(0.0, 1 - self.value(equity) / self.peak)

    def forgive(self, equity: float) -> None:
        """Start measuring the drawdown from here. Only a person may ask for this."""
        self.peak = self.value(equity)
