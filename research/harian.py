"""What one day, week and month can look like in money, for an account of a given size.

Works from research/golden/BTC.csv.gz alone. Every weekday since 2018 is replayed as if it happened today: the same
balance, today's Bitcoin price and spread, 0.01 lot steps and all account brakes. Brakes look at closed trades only.

Usage: python research/harian.py 821 0.5          (balance in USC, percent risk per trade)
       python research/harian.py 821 1 5 3        (also the daily loss limit and the open risk limit, in percent)
Writes results/harian_<balance>_<risk>.csv
"""

import sys

import numpy as np
import pandas as pd
from money import HERE, IDR, PRICE, SPREAD, load

MAX_OPEN_RISK, MAX_POSITIONS, DAILY_LOSS = 0.015, 3, 0.015  # config/live.toml, the first and last can be given
OVERRUN = 1.5


def play_day(day, balance, risk, column, shift=0.0):
    """Profit of one trading day, and the trades that were taken as (exit reason, profit)."""
    closed, waiting, taken = 0.0, [], []
    for t in day:
        closed += sum(profit for end, _, profit in waiting if end <= t.entry_time)
        waiting = [w for w in waiting if w[0] > t.entry_time]
        stop = t.stop_share * PRICE + 1.5 * SPREAD  # money lost by one whole lot
        budget = (balance + closed) * risk
        lots = np.floor(budget / stop * 100 + 1e-9) / 100
        if lots < 0.01:
            if 0.01 * stop > OVERRUN * budget:
                continue
            lots = 0.01
        at_risk = sum(w[1] for w in waiting) + lots * stop
        if closed <= -DAILY_LOSS * balance or len(waiting) >= MAX_POSITIONS:
            continue
        if at_risk > MAX_OPEN_RISK * (balance + closed) * (1 + 1e-9):
            continue
        profit = (getattr(t, column) - shift) * lots * stop
        waiting.append((t.exit_time, lots * stop, profit))
        taken.append((t.exit_reason, profit))
    return closed + sum(w[2] for w in waiting), taken


def replay(trades, balance, risk, column="r", shift=0.0):
    """One row per weekday, days without a trade included."""
    local = trades.entry.dt.tz_localize("UTC").dt.tz_convert("America/New_York") + pd.Timedelta(hours=7)
    groups = {day: list(g.itertuples()) for day, g in trades.groupby(local.dt.date)}
    days = pd.bdate_range(min(groups), max(groups))
    rows, taken = [], []
    for day in days:
        profit, done = play_day(groups.get(day.date(), []), balance, risk, column, shift)
        rows.append((profit, len(done), sum(reason == "stop" for reason, _ in done)))
        taken += done
    return pd.DataFrame(rows, index=days, columns=["profit", "trades", "stops"]), taken


def describe(name, x):
    wins, losses = x[x > 0], x[x < 0]
    marks = {f"persentil_{q}": np.quantile(x, q / 100) for q in (1, 5, 25, 50, 75, 95, 99)}
    return {
        **{"periode": name, "jumlah": len(x), "untung": len(wins) / len(x), "rugi": len(losses) / len(x)},
        **{"rata2": x.mean(), "rata2_saat_untung": wins.mean(), "rata2_saat_rugi": losses.mean()},
        **{"terburuk": x.min(), **marks, "terbaik": x.max()},
    }


def longest(mask):
    best = run = 0
    for hit in mask:
        run = run + 1 if hit else 0
        best = max(best, run)
    return best


if __name__ == "__main__":
    if len(sys.argv) not in (3, 5):
        sys.exit(__doc__)
    balance, risk = float(sys.argv[1]), float(sys.argv[2])
    if len(sys.argv) == 5:
        DAILY_LOSS, MAX_OPEN_RISK = float(sys.argv[3]) / 100, float(sys.argv[4]) / 100
    trades = load("AB")
    recent = trades[trades.entry >= "2022-01-01"]
    half = 0.5 * trades.r.mean()
    lines = []
    for title, frame, column, shift in (
        ("2018-2026", trades, "r", 0.0),
        ("2022-2026", recent, "r", 0.0),
        ("2018-2026, biaya 1,5x dan telat", trades, "r_stress", 0.0),
        ("2018-2026, setengah keunggulan", trades, "r", half),
    ):
        days, taken = replay(frame, balance, risk / 100, column, shift)
        for name, x in (
            ("hari", days.profit),
            ("minggu", days.profit.resample("W").sum()),
            ("bulan", days.profit.resample("ME").sum()),
        ):
            lines.append({"skenario": title, **describe(name, x)})
        if title == "2018-2026":
            stops = [p for reason, p in taken if reason == "stop"]
            ends = [p for reason, p in taken if reason != "stop"]
            good = [p for p in ends if p > 0]
            print(f"{len(taken)} trade, {len(taken) / len(days):.2f} per hari kerja")
            print(f"kena SL {len(stops) / len(taken):.0%}, rata-rata {np.mean(stops):+.2f} USC")
            print(f"tutup jam sesi untung {len(good) / len(taken):.0%}, rata-rata {np.mean(good):+.2f} USC")
            print(f"tutup jam sesi rugi {(len(ends) - len(good)) / len(taken):.0%}")
            print("trade per hari", days.trades.value_counts(normalize=True).sort_index().round(3).to_dict())
            print("SL per hari", days.stops.value_counts(normalize=True).sort_index().round(3).to_dict())
            print("hari rugi beruntun terpanjang", longest(days.profit < 0))
            top = days.profit.sort_values(ascending=False)
            print(f"5% hari terbaik menyumbang {top[: len(top) // 20].sum() / top.sum():.0%} dari hasil")
            for share in (0.015, 0.03, 0.05):
                print(f"rugi lebih dari {share:.1%}: {(days.profit < -share * balance).mean():.1%} hari")
    table = pd.DataFrame(lines).round(3)
    table.to_csv(HERE / "results" / f"harian_{balance:.0f}_{risk:g}.csv", index=False)
    print(f"\nDalam USC, 1 USC = Rp{IDR}\n{table.to_string(index=False)}")
