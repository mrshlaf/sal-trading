"""Downloads free M1 history from Binance's public archive and cleans it. Needs the research extras (pandas)."""

from __future__ import annotations

import hashlib
import io
import urllib.error
import urllib.request
import zipfile
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sal.notify.telegram import tls_context

ARCHIVE = "https://data.binance.vision/data/spot/monthly/klines"
HEADERS = {"User-Agent": "Mozilla/5.0 (python urllib)"}


def months(first: str, last: str) -> Iterator[tuple[int, int]]:
    """'2025-11', '2026-01' -> (2025, 11), (2025, 12), (2026, 1)"""
    (year, month), end = (tuple(int(x) for x in text.split("-")) for text in (first, last))
    while (year, month) <= end:
        yield year, month
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)


def _fetch(url: str) -> bytes:
    with urllib.request.urlopen(
        urllib.request.Request(url, headers=HEADERS), timeout=60, context=tls_context()
    ) as response:
        return response.read()


def download_month(pair: str, year: int, month: int) -> bytes | None:
    """The zip file of one month after checking its checksum, or None when the month does not exist."""
    url = f"{ARCHIVE}/{pair}/1m/{pair}-1m-{year}-{month:02d}.zip"
    try:
        body = _fetch(url)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise
    expected = _fetch(url + ".CHECKSUM").decode().split()[0]
    if hashlib.sha256(body).hexdigest() != expected:
        raise ValueError(f"checksum {pair} {year}-{month:02d} tidak cocok")
    return body


def clean(frame):
    """Drop duplicates, impossible bars, and one-minute spikes of 3% that are gone in the next minute."""
    import numpy as np

    frame = frame.sort_index()
    frame = frame[~frame.index.duplicated()]
    bad = (
        (frame.h < frame[["o", "c", "l"]].max(axis=1) - 1e-9)
        | (frame.l > frame[["o", "c"]].min(axis=1) + 1e-9)
        | (frame.l <= 0)
    )
    frame = frame[~bad]
    jump = np.log(frame.c / frame.c.shift()).abs()
    spike = (jump > 0.03) & (np.log(frame.c.shift(-1) / frame.c.shift()).abs() < 0.005)
    return frame[~spike]


def read_month(body: bytes):
    import numpy as np
    import pandas as pd

    archive = zipfile.ZipFile(io.BytesIO(body))
    rows = pd.read_csv(io.BytesIO(archive.read(archive.namelist()[0])), header=None, usecols=range(6), dtype=str)
    if not rows.iloc[0, 0].isdigit():
        rows = rows.iloc[1:]
    rows = rows.astype(float)
    stamp = rows[0].to_numpy()
    seconds = np.where(stamp > 1e14, stamp / 1e6, stamp / 1e3).astype("int64")  # microseconds since 2025
    index = pd.to_datetime(seconds, unit="s", utc=True)
    return pd.DataFrame(rows.iloc[:, 1:6].to_numpy(), columns=list("ohlcv"), index=pd.DatetimeIndex(index, name="t"))


def download(pair: str, first: str, last: str, folder: Path) -> Path:
    import pandas as pd

    wanted = list(months(first, last))
    with ThreadPoolExecutor(3) as pool:
        bodies = list(pool.map(lambda ym: download_month(pair, *ym), wanted))
    missing = [f"{y}-{m:02d}" for (y, m), body in zip(wanted, bodies, strict=True) if body is None]
    frames = [read_month(body) for body in bodies if body is not None]
    if not frames:
        raise ValueError(f"tidak ada data {pair} untuk {first} sampai {last}")
    if missing:
        print("Bulan yang tidak tersedia:", ", ".join(missing))
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{pair}-{first}-{last}.parquet"
    clean(pd.concat(frames)).to_parquet(path)
    return path
