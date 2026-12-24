"""Second, independent implementation of the rules in docs/STRATEGI.md. It imports nothing from `sal`.

It exists for one reason: the bot's own engine must produce exactly the same trades as this file.
If the two ever disagree, one of them has a bug. It was itself checked against a third, vectorised version.

Usage:  python research/reference_engine.py OUT.csv COIN SPREAD_BPS bars1.parquet [bars2.parquet ...]
Bars :  M1 bid prices, columns o,h,l,c, UTC index.
"""

import argparse
from collections import defaultdict, deque

import pandas as pd

NY = "America/New_York"
SLIP = 0.25  # slippage is 25% of the spread, on the way in and on the way out
OPEN, FLAT = 570, 959  # 09:30 and 15:59 New York, in minutes
EMAS = (9, 21, 50, 200)


class Bar:
    """A finished bar with its Wilder ATR(14) and EMAs."""

    __slots__ = ("atr", "c", "close_t", "ema", "h", "l", "o", "open_t")


def make_bars(m1, minutes):
    g = m1.resample(f"{minutes}min", label="left", closed="left")
    g = g.agg({"o": "first", "h": "max", "l": "min", "c": "last"}).dropna()
    out, atr, ema, pc = [], None, None, None
    rows = zip(g.index.as_unit("s").asi8.tolist(), *(g[k].tolist() for k in "ohlc"), strict=True)
    for n, (t, o, h, l, c) in enumerate(rows, 1):  # noqa: E741
        if n == 1:
            atr, ema = h - l, {k: c for k in EMAS}
        else:
            tr = max(h, pc) - min(l, pc)
            atr += (tr - atr) / min(n, 14)
            ema = {k: v + 2 / (k + 1) * (c - v) for k, v in ema.items()}
        pc = c
        b = Bar()
        b.open_t, b.close_t, b.o, b.h, b.l, b.c, b.atr, b.ema = t, t + minutes * 60, o, h, l, c, atr, ema
        out.append(b)
    return out


def signals(m15, h1, ny_minute, ny_date, ny_weekday, day17):
    """Yield (M15 index, engine, trigger, side, stop distance, H1 trend)."""
    levels, waiting, jh = [], [], 0  # level = [price, kind (+1 resistance, -1 support), expiries]
    history = defaultdict(lambda: deque(maxlen=14))
    date = day = hi = lo = None
    for i, b in enumerate(m15):
        # 1. H1 bars finished by now; the middle of 11 bars is a swing if it is more extreme than the other ten
        fresh = []
        while jh < len(h1) and h1[jh].close_t <= b.close_t:
            jh += 1
            if jh >= 11:
                w, p = h1[jh - 11 : jh], h1[jh - 6]
                expiry = h1[jh - 1].close_t + 10 * 86400
                if all(p.h > x.h for x in w if x is not p):
                    fresh.append([p.h, 1, [expiry]])
                if all(p.l < x.l for x in w if x is not p):
                    fresh.append([p.l, -1, [expiry]])
        if jh == 0:
            continue
        H = h1[jh - 1]
        trend = (H.ema[50] > H.ema[200]) - (H.ema[50] < H.ema[200]) if jh > 201 else 0
        # 2. Yesterday's high and low (days roll at 17:00 New York) are valid all day today
        if day17[i] != day:
            if day is not None:
                waiting += [[hi, 1, [("day", day17[i])]], [lo, -1, [("day", day17[i])]]]
            day, hi, lo = day17[i], b.h, b.l
        else:
            hi, lo = max(hi, b.h), min(lo, b.l)
        # 3. Levels known before this bar become usable now; close neighbours are merged
        for price, kind, expiries in waiting:
            for lv in levels:
                if lv[1] == kind and abs(lv[0] - price) < 0.15 * H.atr:
                    lv[0] = price
                    lv[2] = lv[2] + expiries
                    break
            else:
                levels.append([price, kind, list(expiries)])
        waiting = fresh
        # 4. Engine B: the close is beyond a level by more than 0.10 ATR H1
        side, dist, keep = 0, 0.0, []
        for lv in levels:
            if not any((e[1] == day) if isinstance(e, tuple) else b.close_t <= e for e in lv[2]):
                continue
            beyond = (b.c - lv[0]) * lv[1]
            if beyond > 0.10 * H.atr:
                if i and (m15[i - 1].c - lv[0]) * lv[1] <= 0.10 * H.atr:
                    d = max(beyond + 0.25 * H.atr, 1.5 * b.atr)
                    if d < 3 * H.atr:
                        dist = max(dist, d)
                        side = lv[1] if side in (0, lv[1]) else 9
                continue
            keep.append(lv)
        levels = keep
        if side in (1, -1):
            yield i, "B", "level-break", side, dist, trend
        # 5. Engine C: EMA9 crosses EMA21
        if i:
            a, z = m15[i - 1].ema, b.ema
            if a[9] <= a[21] and z[9] > z[21]:
                yield i, "C", "ema-cross", 1, 2 * b.atr, trend
            elif a[9] >= a[21] and z[9] < z[21]:
                yield i, "C", "ema-cross", -1, 2 * b.atr, trend
        # 6. Engine A: New York weekdays only
        minute = ny_minute[i]
        if ny_date[i] != date:
            date, first, opened, range_done, move_done = ny_date[i], [], None, False, False
        if ny_weekday[i] >= 5:
            continue
        if minute in (OPEN, OPEN + 15):
            first.append(b)
        if minute == OPEN:
            opened = b.o
        if OPEN + 30 <= minute < 780 and len(first) == 2 and not range_done:
            top, bottom = max(x.h for x in first), min(x.l for x in first)
            if b.c > top or b.c < bottom:
                range_done = True
                d = b.c - bottom if b.c > top else top - b.c
                yield i, "A", "opening-range", 1 if b.c > top else -1, min(max(d, b.atr), 3 * H.atr), trend
        if OPEN <= minute < 900 and opened is not None:
            move, r = abs(b.c / opened - 1), history[minute]
            usual = sum(r) / 14 if len(r) == 14 else None
            r.append(move)
            if usual is not None and not move_done and (minute + 15) % 30 == 0:
                s = (b.c > opened * (1 + usual)) - (b.c < opened * (1 - usual))
                if s:
                    move_done = True
                    yield i, "A", "session-move", s, min(max((b.c - opened) * s, b.atr), 3 * H.atr), trend


def simulate(o, h, l, start, end, side, dist, bps):  # noqa: E741
    """Enter at the open of minute `start`. The stop wins a tie. Result in R after costs."""
    spread = o[start] * bps / 1e4
    slip = SLIP * spread
    risk = dist + spread + slip
    if side > 0:
        fill, stop = o[start] + spread + slip, o[start] - dist
        for i in range(start, end):
            if l[i] <= stop:
                price = (stop if i == start else min(stop, o[i])) - slip
                return i, price, "stop", (price - fill) / risk, fill, stop
        price = o[end] - slip
        return end, price, "time", (price - fill) / risk, fill, stop
    fill, stop = o[start] - slip, o[start] + spread + dist
    for i in range(start, end):
        if h[i] + spread >= stop:
            price = (stop if i == start else max(stop, o[i] + spread)) + slip
            return i, price, "stop", (fill - price) / risk, fill, stop
    price = o[end] + spread + slip
    return end, price, "time", (fill - price) / risk, fill, stop


def run(m1, coin, bps, trend_filter=False):
    t = m1.index.as_unit("s").asi8.tolist()
    o, h, l = m1.o.tolist(), m1.h.tolist(), m1.l.tolist()  # noqa: E741
    ny = m1.index.tz_convert(NY)
    minute = ny.hour * 60 + ny.minute
    flat = ny.tz_localize(None).normalize() + pd.Timedelta(minutes=FLAT)
    flat = pd.DatetimeIndex(flat.where(minute < FLAT, flat + pd.Timedelta(days=1)))
    flat_weekday = flat.day_of_week.tolist()
    flat_utc = flat.tz_localize(NY, ambiguous=False, nonexistent="shift_forward").tz_convert("UTC")
    flat_at = m1.index.searchsorted(flat_utc).tolist()
    minute = minute.tolist()
    m15, h1 = make_bars(m1, 15), make_bars(m1, 60)
    opened = pd.to_datetime([b.open_t for b in m15], unit="s", utc=True).tz_convert(NY)
    entry = m1.index.searchsorted(pd.to_datetime([b.close_t for b in m15], unit="s", utc=True)).tolist()
    found = list(
        signals(
            m15,
            h1,
            (opened.hour * 60 + opened.minute).tolist(),
            opened.strftime("%Y%m%d").tolist(),
            opened.day_of_week.tolist(),
            (opened + pd.Timedelta(hours=7)).strftime("%Y%m%d").tolist(),
        )
    )
    rows = []
    for engine in "ABC":
        busy_until = -1
        for i, eng, trigger, side, dist, trend in found:
            if eng != engine or i <= 850 or (trend_filter and side != trend):
                continue
            e = entry[i]
            if e + 1 >= len(o) or t[e] - m15[i].close_t > 300 or t[e] <= busy_until:
                continue
            x = flat_at[e]
            if x >= len(o) or t[x] - t[e] < 1800:
                continue
            if engine != "A" and (flat_weekday[e] >= 5 or 900 <= minute[e] < 1110):
                continue
            out, price, why, r, fill, stop = simulate(o, h, l, e, x, side, dist, bps)
            stress = simulate(o, h, l, e + 1, flat_at[e + 1], side, dist, bps * 1.5)[3]
            busy_until = t[out]
            name = "buy" if side > 0 else "sell"
            entry_part = engine, coin, trigger, name, side == trend, t[e], fill, stop, dist
            rows.append((*entry_part, t[out], price, why, r, stress))
    names = "engine coin trigger side with_trend entry_time entry_price stop distance exit_time exit_price exit_reason"
    return pd.DataFrame(rows, columns=[*names.split(), "r", "r_stress"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out")
    ap.add_argument("coin")
    ap.add_argument("spread_bps", type=float)
    ap.add_argument("bars", nargs="+")
    ap.add_argument("--trend-filter", action="store_true", help="only trade in the direction of H1 EMA50/EMA200")
    a = ap.parse_args()
    data = pd.concat([pd.read_parquet(f) for f in a.bars])
    trades = run(data[~data.index.duplicated()].sort_index(), a.coin, a.spread_bps, a.trend_filter)
    trades.to_csv(a.out, index=False, float_format="%.10g")
    print(trades.groupby("engine").r.agg(["size", "mean"]).round(4).to_string())
