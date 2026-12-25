"""Does fast scalping pay on this account? Written down before looking at any result (docs/PLAN.md section 11).

Idea: decide on every closed minute (or 5 minutes), hold for at most an hour, close by the clock.
What is measured: how far price moves in the direction of the signal, in units of 0.01% (bps), entering at the open of
the next minute. Every signal is one number per direction, so a loser as "follow" would be a winner as "fade": both
sides of each idea are judged by the same number. A stop or a take profit only changes when a trade ends. It cannot
create a move that is not there, so an idea whose move is smaller than the cost fails with any stop or target.

Cost per round trip at the broker: the spread plus a slip of 0.25x spread on both sides. BTC: 1.358 bps, so 2.04 bps,
and 3.06 under stress (1.5x). Gold and Nasdaq use their own spread.

An idea passes only when all of this is true:
  1. at least 300 signals and a move larger than the stress cost in 2018-2021 AND in 2022-2026 (same direction)
  2. t of the net result (per day, normal cost) at least 3, because about 100 combinations are tried
  3. still above the normal cost in the last 12 months
  4. same direction on data that was not used to pick it: ETH for BTC, 2011-2017 for gold and Nasdaq

Usage: python research/scalping.py BTC                                   (or ETH, from data/minutes)
       python research/scalping.py EMAS 0.656 old.parquet new.parquet    (name, spread in bps, M1 files in UTC)
Writes results/scalping_<name>.csv
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).parent
SPREAD = {"BTC": 1.358, "ETH": 4.54}
HOLD = (5, 15, 30, 60)


def ema(x, n):
    return pd.Series(x).ewm(span=n, adjust=False).mean().to_numpy()


def rsi(c, n=14):
    d = np.diff(c, prepend=c[0])
    up = pd.Series(np.maximum(d, 0)).ewm(alpha=1 / n, adjust=False).mean()
    down = pd.Series(np.maximum(-d, 0)).ewm(alpha=1 / n, adjust=False).mean()
    return (100 - 100 / (1 + up / down.replace(0, np.nan))).fillna(50).to_numpy()


def crossed(a, b):
    """+1 where a goes above b, -1 where it goes below, else 0."""
    s = np.sign(a - b)
    return np.where((s != np.roll(s, 1)) & (s != 0), s, 0) * (np.arange(len(s)) > 0)


def first(mask_up, mask_down):
    """Only the first bar of a run, so one move is not counted twenty times."""
    up = mask_up & ~np.roll(mask_up, 1)
    down = mask_down & ~np.roll(mask_down, 1)
    return up.astype(int) - down.astype(int)


def ideas(bars, minutes):
    """All signals on one timeframe. `minutes` is the length of a bar."""
    h, low, c, v = (bars[k].to_numpy(float) for k in "hlcv")
    s = pd.Series
    day = max(1, 1440 // minutes)
    ret = np.log(c / np.roll(c, 1))
    ret[0] = 0
    out = {}
    for look in (15, 30, 60, 120, 240):
        n = look // minutes
        if n < 3:
            continue
        top, bottom = s(h).shift().rolling(n).max().to_numpy(), s(low).shift().rolling(n).min().to_numpy()
        broken = first(c > top, c < bottom)
        out[f"tembus rentang {look} menit"] = broken
        if v.any():  # the gold and index files have no volume
            busy = v > 3 * s(v).shift().rolling(day).mean().to_numpy()
            out[f"tembus rentang {look} menit, volume 3x"] = broken * busy
    for k in (2, 3, 4, 6):
        span = max(1, 5 // minutes)
        move = s(ret).rolling(span).sum().to_numpy()
        usual = s(move).shift().rolling(day).std().to_numpy()
        out[f"lonjakan 5 menit > {k} sigma"] = first(move > k * usual, move < -k * usual)
    e9, e21, e50, e200 = ema(c, 9), ema(c, 21), ema(c, 50), ema(c, 200)
    out["silang EMA 9/21"] = crossed(e9, e21).astype(int)
    out["silang EMA 21/50"] = crossed(e21, e50).astype(int)
    trend = np.sign(e50 - e200)
    back = crossed(c, e21)
    out["kembali ke arah tren (EMA50/200, tutup balik lewat EMA21)"] = np.where(back == trend, back, 0).astype(int)
    r = rsi(c)
    for edge in (20, 30):
        out[f"RSI14 lewat {100 - edge}/{edge}"] = first(r > 100 - edge, r < edge)
    mid, dev = s(c).rolling(20).mean().to_numpy(), s(c).rolling(20).std().to_numpy()
    out["tutup di luar Bollinger 20/2"] = first(c > mid + 2 * dev, c < mid - 2 * dev)
    stamp = bars.index
    date = stamp.normalize()
    typical = (h + low + c) / 3
    weight = v if v.any() else np.ones(len(v))
    volume = s(weight, index=stamp).groupby(date).cumsum().to_numpy()
    vwap = s(typical * weight, index=stamp).groupby(date).cumsum().to_numpy() / np.where(volume > 0, volume, np.nan)
    gap = np.log(c / vwap)
    wide = s(gap).shift().rolling(5 * day).std().to_numpy()
    out["jauh dari VWAP harian > 2 sigma"] = first(gap > 2 * wide, gap < -2 * wide)
    return out


def main(name, spread=None, files=()):
    folder = HERE.parent / "data" / "minutes"
    files = files or sorted(folder.glob(f"{name}USDT-*.parquet"))
    cost = (spread or SPREAD[name]) * 1.5
    m = pd.concat([pd.read_parquet(f) for f in files]).sort_index()
    m = m[~m.index.duplicated()]
    m.index = m.index.tz_convert("UTC").tz_localize(None) if m.index.tz is not None else m.index
    minute = (m.index.to_numpy().astype("datetime64[m]").astype("int64")).astype(int)
    opens = m.o.to_numpy(float)
    weekdays = len(pd.bdate_range(m.index[0], m.index[-1]))
    last_year = m.index[-1] - pd.Timedelta(days=365)
    rows = []
    for size in (1, 5):
        bars = m if size == 1 else m.resample("5min").agg(dict(o="first", h="max", l="min", c="last", v="sum")).dropna()
        closed = bars.index.to_numpy().astype("datetime64[m]").astype("int64").astype(int) + size
        entry = np.searchsorted(minute, closed)
        for idea, signal in ideas(bars, size).items():
            at = np.flatnonzero(signal)
            at = at[(entry[at] + 1 < len(minute))]
            at = at[minute[entry[at]] - closed[at] <= 2]  # the market must still be trading
            side, start = signal[at], entry[at]
            when = m.index[start]
            ny = when.tz_localize("UTC").tz_convert("America/New_York")
            keep = np.asarray((ny + pd.Timedelta(hours=7)).day_of_week < 5)  # same weekdays as the live bot
            side, start, when = side[keep], start[keep], when[keep]
            for hold in HOLD:
                end = np.searchsorted(minute, minute[start] + hold)
                ok = end < len(minute)
                move = side[ok] * np.log(opens[end[ok]] / opens[start[ok]]) * 1e4
                t = when[ok]
                x = pd.Series(move, index=t)
                early, late, year = x[t < "2022"], x[t >= "2022"], x[t >= last_year]
                way = np.sign(x.mean()) or 1.0  # follow the signal, or fade it
                net = (way * x - cost).groupby(t.date).sum()
                score = net.mean() / net.std() * np.sqrt(len(net))
                rows.append(
                    dict(
                        timeframe=f"M{size}",
                        ide=idea,
                        tahan=hold,
                        arah="ikuti" if way > 0 else "lawan",
                        sinyal=len(x),
                        per_hari=len(x) / weekdays,
                        gerak=way * x.mean(),
                        gerak_18_21=way * early.mean(),
                        gerak_22_26=way * late.mean(),
                        gerak_12_bulan=way * year.mean(),
                        bersih=way * x.mean() - cost,
                        t_bersih=score,
                        benar=(way * x > cost).mean(),
                        lulus=min(len(early), len(late)) >= 300
                        and score >= 3
                        and way * year.mean() > cost
                        and min(way * early.mean(), way * late.mean()) > 1.5 * cost,
                    )
                )
    table = pd.DataFrame(rows).round(3)
    table.to_csv(HERE / "results" / f"scalping_{name}.csv", index=False)
    return table


if __name__ == "__main__":
    pd.set_option("display.width", 250, "display.max_rows", 500, "display.max_colwidth", 60)
    given = sys.argv[1:]
    t = main(given[0].upper(), float(given[1]) if len(given) > 1 else None, given[2:])
    print(given[0], len(t), "kombinasi, lulus syarat 1 sampai 3:", int(t.lulus.sum()))
    print(t.sort_values("t_bersih", ascending=False).head(12).to_string(index=False))
