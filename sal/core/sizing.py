"""How many lots to trade so that a stop costs the planned share of the account."""

from __future__ import annotations

from math import floor
from typing import NamedTuple


class Size(NamedTuple):
    lots: float
    risk: float  # account currency lost when the stop is hit
    problem: str | None = None


def position_size(
    budget: float, loss_per_lot: float, minimum: float, step: float, maximum: float, overrun: float = 1.5
) -> Size:
    """Round down to the broker's lot step.

    When even the smallest lot is above the budget it is still allowed up to `overrun` times the budget;
    beyond that the trade is skipped, because risking more "just this once" is how small accounts die.
    """
    if budget <= 0 or loss_per_lot <= 0:
        return Size(0.0, 0.0, "no-budget")
    lots = min(floor(budget / loss_per_lot / step + 1e-9) * step, maximum)
    if lots < minimum - 1e-12:
        if minimum * loss_per_lot > overrun * budget:
            return Size(0.0, minimum * loss_per_lot, "min-lot")
        lots = minimum
    lots = round(lots, 8)
    return Size(lots, lots * loss_per_lot)
