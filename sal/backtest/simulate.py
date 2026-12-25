"""What happens to one position after entry, minute by minute.

The assumptions are deliberately unfavourable: enter at the open of the next minute, pay the full spread,
pay slippage on the way in and on the way out, and when a minute touches the stop the stop wins.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from sal.data.minutes import Minutes

SLIPPAGE = 0.25  # x spread, on every market fill
STRESS = 1.5  # the stress test multiplies spread and slippage by this and enters one minute late


@dataclass(frozen=True, slots=True)
class Outcome:
    index: int  # minute in which the position ended
    price: float
    reason: str  # "stop", "time" or "target"
    r: float  # result in units of risk, after costs
    fill: float
    stop: float


def simulate(
    m: Minutes, start: int, end: int, side: int, distance: float, spread: float, target: float | None = None
) -> Outcome:
    """Enter at the open of minute `start`; leave at the stop, or at the open of minute `end`.

    `target` is a profit in R at which a waiting order takes the money. It fills at its own price, without slippage.
    """
    slip = SLIPPAGE * spread
    risk = distance + spread + slip
    first = m.open[start]
    prices = enumerate(zip(m.low[start:end], m.high[start:end], strict=True), start)
    if side > 0:  # bought at the ask, stopped by the bid
        fill, stop = first + spread + slip, first - distance
        goal = math.inf if target is None else fill + target * risk
        for i, (low, high) in prices:
            if low <= stop:
                price = (stop if i == start else min(stop, m.open[i])) - slip
                return Outcome(i, price, "stop", (price - fill) / risk, fill, stop)
            if high >= goal:
                return Outcome(i, goal, "target", target, fill, stop)
        price = m.open[end] - slip
        return Outcome(end, price, "time", (price - fill) / risk, fill, stop)
    fill, stop = first - slip, first + spread + distance  # sold at the bid, stopped by the ask
    goal = -math.inf if target is None else fill - target * risk
    for i, (low, high) in prices:
        if high + spread >= stop:
            price = (stop if i == start else max(stop, m.open[i] + spread)) + slip
            return Outcome(i, price, "stop", (fill - price) / risk, fill, stop)
        if low + spread <= goal:
            return Outcome(i, goal, "target", target, fill, stop)
    price = m.open[end] + spread + slip
    return Outcome(end, price, "time", (fill - price) / risk, fill, stop)
