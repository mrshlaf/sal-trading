"""What the backtest means in money: account size, risk per trade, and years in which the edge is weaker.

Works from research/golden/BTC.csv.gz alone, so nothing has to be downloaded.

Usage: python research/money.py AB      (or ABC)
Writes skenario_12bulan_, akun_kecil_ and batas_wajar_<engines>.csv to research/results/
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).parent
SPREAD_BPS = 1.358
PRICE, SPREAD = 47_141.0, 6.40  # Bitcoin at the broker on 19 December 2026
IDR = 165  # rupiah per USC
RISKS = (0.25, 0.35, 0.5, 1.0)  # percent of the account per trade


def load(engines):
    trades = pd.read_csv(HERE / "golden" / "BTC.csv.gz")
    trades = trades[trades.engine.isin(list(engines))].sort_values("entry_time", kind="stable")
    trades["entry"] = pd.to_datetime(trades.entry_time, unit="s")
    trades = trades[trades.entry >= "2018-02-01"]  # the first weeks of 2018 only warm up the indicators
    markup = np.where(trades.side == "buy", 1.25, -0.25) * SPREAD_BPS / 1e4
    trades["stop_share"] = trades.distance / (trades.entry_price / (1 + markup))  # stop distance / price
    return trades


def by_week(trades):
    week = (trades.entry_time // 86400 + 3) // 7
    groups = {k: g.to_numpy() for k, g in trades.r.groupby(week)}
    return [groups.get(k, np.array([])) for k in range(week.min(), week.max() + 1)]


def scenarios(trades, years=3000):
    """Build one-year futures out of random past weeks, with all, half or none of the average edge left."""
    rng = np.random.default_rng(7)
    weeks = by_week(trades)
    mean, rows = trades.r.mean(), []
    for risk in RISKS:
        for left in (1.0, 0.5, 0.0):
            growth, fall, eight = np.empty(years), np.empty(years), np.empty(years)
            for i, picks in enumerate(rng.integers(0, len(weeks), (years, 52))):
                parts = [weeks[k] - (1 - left) * mean for k in picks]
                curve = np.r_[1, np.cumprod(1 + risk / 100 * np.concatenate(parts))]
                growth[i] = curve[-1] - 1
                fall[i] = (1 - curve / np.maximum.accumulate(curve)).max()
                eight[i] = np.concatenate(parts[:8]).sum()
            rows.append(
                {
                    "risiko": f"{risk}%",
                    "edge_tersisa": f"{left:.0%}",
                    "hasil_12_bulan_tengah": np.median(growth),
                    "terburuk_10%": np.quantile(growth, 0.1),
                    "terbaik_10%": np.quantile(growth, 0.9),
                    "peluang_tahun_rugi": (growth < 0).mean(),
                    "peluang_8_minggu_rugi": (eight < 0).mean(),
                    "drawdown_tengah": np.median(fall),
                    "drawdown_5%_terburuk": np.quantile(fall, 0.95),
                    "peluang_drawdown_15%": (fall > 0.15).mean(),
                }
            )
    return pd.DataFrame(rows).round(3)


def normal_range(trades, tries=20000):
    """How bad a period can be by plain bad luck. Results below the 1% line mean that something is wrong."""
    rng = np.random.default_rng(7)
    totals, counts = np.array([(w.sum(), len(w)) for w in by_week(trades)]).T
    mean, rows = trades.r.mean(), []
    for length in (4, 8, 13, 26, 52):
        picks = rng.integers(0, len(totals), (tries, length))
        result, number = totals[picks].sum(axis=1), counts[picks].sum(axis=1)
        half = result - 0.5 * mean * number
        rows.append(
            {
                "minggu": length,
                "trade_tengah": int(np.median(number)),
                "R_tengah": np.median(result),
                "R_5%_terburuk": np.quantile(result, 0.05),
                "R_1%_terburuk": np.quantile(result, 0.01),
                "peluang_rugi": (result < 0).mean(),
                "R_tengah_setengah_edge": np.median(half),
                "peluang_rugi_setengah_edge": (half < 0).mean(),
            }
        )
    return pd.DataFrame(rows).round(2)


def small_accounts(trades):
    """The trades since 2022 at today's price, with 0.01 lot steps and the 1.5x rule for the smallest lot."""
    t = trades[trades.entry >= "2022-01-01"]
    stop = t.stop_share.to_numpy() * PRICE + 1.5 * SPREAD  # money lost by one whole lot
    r, months = t.r.to_numpy(), t.entry.dt.to_period("M")
    weekdays, rows = len(pd.bdate_range("2022-01-01", "2026-11-30")), []
    for risk in RISKS:
        for balance in (600, 850, 1200, 1800, 3000, 6000, 60000):
            lots = np.floor(balance * risk / 100 / stop * 100 + 1e-9) / 100
            allowed = (lots < 0.01) & (0.01 * stop <= 1.5 * risk / 100 * balance)
            lots = np.where(allowed, 0.01, lots)
            taken, profit = lots >= 0.01, lots * stop * r
            month = pd.Series(profit, index=months).groupby(level=0).sum()
            half = (profit.sum() - 0.5 * r.mean() * (lots * stop).sum()) / len(month)
            curve = np.r_[0, profit.cumsum()]
            rows.append(
                {
                    "risiko": f"{risk}%",
                    "modal_usc": balance,
                    "modal_rp": balance * IDR,
                    "sinyal_diambil": round(taken.mean(), 2),
                    "entry_per_hari": round(taken.sum() / weekdays, 1),
                    "usc_per_bulan": round(month.mean(), 1),
                    "rp_per_bulan": round(month.mean() * IDR),
                    "rp_per_bulan_setengah_edge": round(half * IDR),
                    "bulan_terburuk_usc": round(month.min()),
                    "drawdown": round((np.maximum.accumulate(curve) - curve).max() / balance, 2),
                }
            )
    return pd.DataFrame(rows)


if __name__ == "__main__":
    names = sys.argv[1] if len(sys.argv) > 1 else "AB"
    data = load(names)
    folder = HERE / "results"
    folder.mkdir(exist_ok=True)
    tables = {
        "skenario_12bulan": scenarios(data),
        "akun_kecil": small_accounts(data),
        "batas_wajar": normal_range(data),
    }
    for name, frame in tables.items():
        frame.to_csv(folder / f"{name}_{names}.csv", index=False)
        print(f"\n{name}_{names}\n{frame.to_string(index=False)}")
