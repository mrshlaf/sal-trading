"""What is left of the bot's own entries when they are closed by the clock after a fixed time?

Same entries, same stop, same costs as research/golden/BTC.csv.gz. Only the moment of closing changes, so the table
shows where the money of a trade is made: in the first half hour, or later.

Usage: python research/holding.py          (needs the BTC files of data/minutes)
Writes results/lama_pegang.csv
"""

from pathlib import Path

import numpy as np
import pandas as pd
from money import SPREAD_BPS, load

HERE = Path(__file__).parent
MINUTES = (15, 30, 60, 120, 240, 480)
LAST_YEAR = pd.Timestamp("2025-12-01")


def main():
    trades = load("ABC").reset_index(drop=True)
    files = sorted((HERE.parent / "data" / "minutes").glob("BTCUSDT-*.parquet"))
    prices = pd.concat([pd.read_parquet(file, columns=["o"]) for file in files]).sort_index()
    index = prices.index.tz_convert("UTC").tz_localize(None) if prices.index.tz is not None else prices.index
    seconds, opens = index.to_numpy().astype("datetime64[s]").astype("int64"), prices.o.to_numpy(float)
    entry, entry_price = trades.entry_time.to_numpy(), trades.entry_price.to_numpy()
    side = np.where(trades.side == "buy", 1, -1)
    risk, spread = np.abs(entry_price - trades.stop.to_numpy()), entry_price * SPREAD_BPS / 1e4

    def closed_after(minutes):
        end = np.minimum(np.searchsorted(seconds, entry + minutes * 60), len(opens) - 1)
        price = np.where(side > 0, opens[end] - 0.25 * spread, opens[end] + 1.25 * spread)
        already_over = trades.exit_time.to_numpy() <= entry + minutes * 60  # by the stop or the end of the session
        return np.where(already_over, trades.r, side * (price - entry_price) / risk)

    results = {f"{n} menit": closed_after(n) for n in MINUTES} | {"sampai jam tutup": trades.r.to_numpy()}
    day, rows = (trades.entry + pd.Timedelta(hours=3)).dt.date.to_numpy(), []
    for engines in ("AB", "C"):
        chosen = trades.engine.isin(list(engines)).to_numpy()
        when = trades.entry[chosen]
        for name, result in results.items():
            r = pd.Series(result[chosen], index=when.index)
            daily = r.groupby(day[chosen]).sum()
            rows.append(
                {
                    "mesin": engines,
                    "ditutup": name,
                    "trade": len(r),
                    "rata_r": r.mean(),
                    "r_18_21": r[when < "2022"].mean(),
                    "r_22_26": r[when >= "2022"].mean(),
                    "r_12_bulan": r[when >= LAST_YEAR].mean(),
                    "menang": (r > 0).mean(),
                    "t": daily.mean() / daily.std() * np.sqrt(len(daily)),
                }
            )
    table = pd.DataFrame(rows).round(3)
    table.to_csv(HERE / "results" / "lama_pegang.csv", index=False)
    print(table.to_string(index=False))


if __name__ == "__main__":
    main()
