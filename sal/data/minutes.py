"""One-minute price history stored by column."""

from __future__ import annotations

import csv
import gzip
from array import array
from bisect import bisect_left
from collections.abc import Iterable, Iterator
from itertools import pairwise
from pathlib import Path

from sal.core.bars import Bar, merge
from sal.core.clock import QUARTER


class Minutes:
    """M1 bid bars. Columns keep nine years small in memory and searchable by time."""

    __slots__ = ("close", "high", "low", "open", "spread", "time")

    def __init__(self, time: array, open: array, high: array, low: array, close: array, spread: array | None = None):
        if any(later <= earlier for earlier, later in pairwise(time)):
            raise ValueError("minutes must be in time order without duplicates")
        self.time, self.open, self.high, self.low, self.close = time, open, high, low, close
        self.spread = spread  # price units per minute, or None when the backtest assumes a spread

    def __len__(self) -> int:
        return len(self.time)

    @classmethod
    def from_bars(cls, bars: Iterable[Bar], spread: Iterable[float] | None = None) -> Minutes:
        columns = array("q"), array("d"), array("d"), array("d"), array("d")
        for bar in bars:
            for column, value in zip(columns, bar, strict=True):
                column.append(value)
        return cls(*columns, spread=None if spread is None else array("d", spread))

    @classmethod
    def read(cls, *paths: str | Path) -> Minutes:
        """Read .csv, .csv.gz (time,open,high,low,close) or .parquet files that follow each other in time."""
        if all(Path(p).suffix == ".parquet" for p in paths):
            return cls(*_read_parquet(paths))
        rows = {}
        for path in paths:
            with (gzip.open if str(path).endswith(".gz") else open)(path, "rt", newline="") as file:
                for row in csv.DictReader(file):
                    rows[int(row["time"])] = [float(row[name]) for name in ("open", "high", "low", "close")]
        return cls.from_bars(Bar(t, *rows[t]) for t in sorted(rows))

    def bars(self) -> Iterator[Bar]:
        return map(Bar, self.time, self.open, self.high, self.low, self.close)

    def quarters(self) -> Iterator[Bar]:
        return merge(self.bars(), QUARTER)

    def find(self, ts: int) -> int:
        """Index of the first minute at or after `ts`."""
        return bisect_left(self.time, ts)


def _read_parquet(paths) -> list[array]:
    import pandas as pd  # only research files need pandas

    frame = pd.concat([pd.read_parquet(path, columns=list("ohlc")) for path in paths])
    frame = frame[~frame.index.duplicated()].sort_index()
    columns = [array("q", frame.index.as_unit("s").asi8.tobytes())]
    return columns + [array("d", frame[name].to_numpy("float64").tobytes()) for name in "ohlc"]
