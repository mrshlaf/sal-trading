"""Price bars. All prices are bid prices, all times are UTC epoch seconds of the bar's open."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from typing import NamedTuple


class Bar(NamedTuple):
    time: int
    open: float
    high: float
    low: float
    close: float


def merge(bars: Iterable[Bar], seconds: int) -> Iterator[Bar]:
    """Combine small bars into larger ones aligned to UTC. The last, possibly unfinished, bar is included."""
    current: Bar | None = None
    for bar in bars:
        start = bar.time - bar.time % seconds
        if current is None or start != current.time:
            if current is not None:
                yield current
            current = Bar(start, bar.open, bar.high, bar.low, bar.close)
        else:
            current = Bar(start, current.open, max(current.high, bar.high), min(current.low, bar.low), bar.close)
    if current is not None:
        yield current


def is_valid(bar: Bar) -> bool:
    return 0 < bar.low <= min(bar.open, bar.close) and bar.high >= max(bar.open, bar.close)
