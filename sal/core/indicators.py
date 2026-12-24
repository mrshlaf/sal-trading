"""Indicators that move one finished bar at a time, so they cannot see the future."""

from __future__ import annotations

from sal.core.bars import Bar


class Ema:
    __slots__ = ("_weight", "value")

    def __init__(self, length: int) -> None:
        self._weight = 2 / (length + 1)
        self.value: float | None = None

    def update(self, price: float) -> float:
        self.value = price if self.value is None else self.value + self._weight * (price - self.value)
        return self.value


class Atr:
    """Wilder's average true range. Until `length` bars exist it is the plain average of what is there."""

    __slots__ = ("_count", "_length", "_previous_close", "value")

    def __init__(self, length: int = 14) -> None:
        self._length = length
        self._count = 0
        self._previous_close = 0.0
        self.value = 0.0

    def update(self, bar: Bar) -> float:
        self._count += 1
        if self._count == 1:
            self.value = bar.high - bar.low
        else:
            true_range = max(bar.high, self._previous_close) - min(bar.low, self._previous_close)
            self.value += (true_range - self.value) / min(self._count, self._length)
        self._previous_close = bar.close
        return self.value
