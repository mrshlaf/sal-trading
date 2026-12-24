"""From trades in R to money: lot sizes, the smallest lot, and the account brakes."""

from __future__ import annotations

import heapq
from collections.abc import Iterable
from dataclasses import dataclass, field

from sal.backtest.run import Trade
from sal.core import clock
from sal.core.risk import AccountState, Limits, Performance, entry_block
from sal.core.sizing import position_size


@dataclass
class AccountResult:
    start: float
    final: float
    max_drawdown: float
    taken: int
    skipped: dict[str, int]
    months: dict[str, float] = field(default_factory=dict)  # "2026-11" -> return
    halted_at: int | None = None

    @property
    def growth(self) -> float:
        return self.final / self.start - 1


def run_account(
    trades: Iterable[Trade], balance: float, limits: Limits, *, min_lot: float = 0.01, step: float = 0.01, stress=False
) -> AccountResult:
    """Follow the balance through the trades, one lot being one coin (Exness BTCUSD and ETHUSD).

    Equity between entry and exit is not followed, so the drawdown is measured on closed trades only.
    """
    start, taken = balance, 0
    skipped: dict[str, int] = {}
    months: dict[str, float] = {}
    month, month_start = "", balance
    performance: Performance | None = None
    deepest, halted_at = 0.0, None
    waiting: list[tuple[int, int, float, float]] = []  # exit time, order, risk, profit

    def settle(until: int) -> None:
        nonlocal balance, deepest, month, month_start, halted_at
        while waiting and waiting[0][0] <= until:
            time, _, _, profit = heapq.heappop(waiting)
            name = f"{clock.jakarta(time):%Y-%m}"
            if name != month:
                if month:
                    months[month] = balance / month_start - 1
                month, month_start = name, balance
            balance += profit
            performance.update(balance, clock.trading_day(time))
            deepest = max(deepest, performance.drawdown(balance))
            if halted_at is None and deepest >= limits.max_drawdown:
                halted_at = time

    for number, t in enumerate(sorted(trades, key=lambda t: t.entry_time)):
        if performance is None:
            performance = Performance.start(balance, clock.trading_day(t.entry_time))
        settle(t.entry_time)
        performance.update(balance, clock.trading_day(t.entry_time))
        loss = abs(t.entry_price - t.stop)
        size = position_size(balance * limits.risk_per_trade, loss, min_lot, step, 1e9, limits.min_lot_overrun)
        state = AccountState(
            equity=balance,
            day_change=performance.day_change(balance),
            drawdown=0.0,  # the brake is reported in halted_at instead of ending the test
            open_risk=sum(w[2] for w in waiting),
            open_positions=len(waiting),
        )
        problem = size.problem or entry_block(state, limits, size.risk)
        if problem:
            skipped[problem] = skipped.get(problem, 0) + 1
            continue
        taken += 1
        heapq.heappush(waiting, (t.exit_time, number, size.risk, (t.r_stress if stress else t.r) * size.risk))
    settle(1 << 60)
    if month:
        months[month] = balance / month_start - 1
    return AccountResult(start, balance, deepest, taken, skipped, months, halted_at)
