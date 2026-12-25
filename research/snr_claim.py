"""Support and resistance only: enter where price turns at a level, and claim the profit early. Does that pay?

The owner's idea of 25 December 2026: focus on SNR, enter as soon as a good level is about to turn the price, take the
money once the trade is ahead. Everything below was written before any result was seen (docs/PLAN.md section 11).

Levels    biasa       H1 swings (5 bars on both sides, valid 10 days) and the previous trading day's high and low
          kuat        the same levels, but only from the second time that they hold
          besar       H4 swings (5 bars on both sides, valid 30 days)
Entries   tolak       a bar reaches the level (within 0.1 ATR H1) and closes back in the best 40% of the bar, M5 or M15
          konfirmasi  after that, one of the next three bars closes beyond the end of the bar, M5 or M15
          langsung    a limit order on the level itself, no waiting
          retest      the level was broken within a day, price returns to it and is turned away, M5 or M15
Stops     dekat       behind the wick plus 0.25 ATR M15, at least 1.5 ATR M15
          jauh        twice as far
Claims    TP          at 0.3R, 0.5R, 1R, 1.5R or 2R
          ikuti       once 0.5R ahead follow the best price at 0.25R, or once 1R ahead at 0.5R
          SNR depan   at the next level on the other side, only when that is at least 1R away
          jam tutup   no claim, close at 15:59 New York like the live bot
Filters   semua | searah tren (EMA50/200 of H1) | datar (those two less than 1 ATR H1 apart)

Costs, trading hours and one position at a time are those of the live bot. When a minute touches both the stop and the
target, the stop wins. 3 levels x 7 entries x 2 stops x 9 claims x 3 filters = 1134 combinations.

A combination passes only when all of this is true:
  1. at least 300 trades, and a profit in 2018-2021 AND in 2022-2026 with 1.5 times the costs
  2. t of the result (per day) at least 3.5, because more than a thousand combinations are tried
  3. a profit in the last 12 months
  4. on coins that were not used to pick it, before costs: an average above zero with t at least 2
What passes is first recorded without money for three months. What does not pass is not traded.

Usage: python research/snr_claim.py BTC                    (or ETH, from data/minutes)
       python research/snr_claim.py LAIN file.parquet ...  (rule 4: files named <COIN>USDT*.parquet, M1 in UTC)
       python research/snr_claim.py BUKU                   (next to engines A and B, on Bitcoin)
Writes results/snr_klaim_<name>.csv, results/snr_klaim_koin_lain.csv and results/snr_klaim_buku.csv
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).parent
SPREAD = {"BTC": 1.358, "ETH": 4.54}
SLIP = 0.25  # x spread
TARGETS = (0.3, 0.5, 1.0, 1.5, 2.0)
TRAILS = ((0.5, 0.25), (1.0, 0.5))  # (start, distance) in R
START = 1_517_443_200  # 1 February 2018, the weeks before that only warm up the indicators
DAY, NEVER = 86400, 1 << 40
NAMES = ("level", "masuk", "sl", "klaim", "saring")
FAMILY = {"biasa": "biasa", "kuat": "biasa", "besar": "besar"}
IDEA = [("biasa", "tolak M15", "dekat", f"TP {k}R", "semua") for k in (0.3, 0.5, 1.0)]  # the idea to the letter
PASSED = ("biasa", "retest M5", "jauh", "TP 0.5R", "datar")  # became engine D
ALMOST = ("biasa", "retest M5", "dekat", "jam tutup", "semua")  # t 3.38 where 3.5 was asked


# --- prices


def read(files):
    """M1 bars with the columns o, h, l, c and the time in UTC as the index."""
    frame = pd.concat([pd.read_parquet(f, columns=["o", "h", "l", "c"]) for f in files]).sort_index()
    return frame[~frame.index.duplicated()]


class Market:
    """Minutes, and bars built from them. Every bar knows the ATR of M15 and H1 and the trend at its close."""

    def __init__(self, frame):
        index = frame.index.tz_convert("UTC").tz_localize(None) if frame.index.tz is not None else frame.index
        self.t = index.to_numpy().astype("datetime64[s]").astype("int64")
        self.o, self.h, self.l, self.c = (frame[x].to_numpy(float) for x in "ohlc")
        hour, quarter = self.bars(60), self.bars(15)
        fast, slow = (pd.Series(hour["c"]).ewm(span=n, adjust=False).mean().to_numpy() for n in (50, 200))
        self.known = {
            "atr_m15": (quarter["close_t"], atr(quarter)),
            "atr_h1": (hour["close_t"], atr(hour)),
            "gap": (hour["close_t"], (fast - slow) / atr(hour)),
        }

    def bars(self, minutes):
        key = self.t // (60 * minutes)
        first = np.flatnonzero(np.r_[True, np.diff(key) > 0])
        last = np.r_[first[1:], len(key)] - 1
        return {
            "close_t": (key[first] + 1) * 60 * minutes,
            "o": self.o[first],
            "h": np.maximum.reduceat(self.h, first),
            "l": np.minimum.reduceat(self.l, first),
            "c": self.c[last],
        }

    def at(self, name, moments):
        """The last value that was known at these moments."""
        times, values = self.known[name]
        return values[np.maximum(np.searchsorted(times, moments, side="right") - 1, 0)]


def atr(b, n=14):
    before = np.r_[b["c"][0], b["c"][:-1]]
    true_range = np.maximum(b["h"], before) - np.minimum(b["l"], before)
    return pd.Series(true_range).ewm(alpha=1 / n, adjust=False).mean().to_numpy()


def new_york(moments):
    """Minute of the day, trading day (rolls at 17:00) and the time of the next 15:59, all in New York."""
    local = pd.DatetimeIndex(pd.to_datetime(moments, unit="s", utc=True)).tz_convert("America/New_York")
    minute = (local.hour * 60 + local.minute).to_numpy()
    wall = local.tz_localize(None)
    day = (wall + pd.Timedelta(hours=7)).to_numpy().astype("datetime64[D]").astype("int64")
    close = wall.normalize() + pd.Timedelta(minutes=959) + pd.to_timedelta((minute >= 959).astype(int), unit="D")
    close = close.tz_localize("America/New_York", ambiguous=False, nonexistent="shift_forward").tz_convert("UTC")
    return minute, day, close.tz_localize(None).to_numpy().astype("datetime64[s]").astype("int64")


# --- levels


def swings(b, life, wing=5):
    """(born, until, price, kind) of every swing. A swing is known when the last bar of its right wing closes."""
    found = []
    for kind, price in ((1, b["h"]), (-1, b["l"])):
        s = pd.Series(price * kind)
        side = s.rolling(wing).max()
        at = np.flatnonzero((s > side.shift(1)) & (s > side.shift(-wing)))
        born = b["close_t"][at + wing]
        found += zip(born, born + life, price[at], [kind] * len(at), strict=True)
    return found


def day_levels(market):
    b = market.bars(15)
    _, day, _ = new_york(b["close_t"] - 900)
    first = np.flatnonzero(np.r_[True, np.diff(day) != 0])
    top, bottom = np.maximum.reduceat(b["h"], first), np.minimum.reduceat(b["l"], first)
    start = b["close_t"][first] - 900
    until = np.r_[start[1:], b["close_t"][-1]]
    return [
        (start[i], until[i], price[i - 1], kind)
        for i in range(1, len(first))
        for price, kind in ((top, 1), (bottom, -1))
    ]


class Life:
    """A level on one timeframe: the bars in which it counted, and the bar that broke it (or None)."""

    __slots__ = ("end", "first", "kind", "price", "until")

    def __init__(self, first, until, price, kind):
        self.first, self.until, self.price, self.kind, self.end = first, until, price, kind, None


def live_through(levels, b, atr_h1):
    """Levels end when a close breaks them, when a newer one appears right next to them, or when they are too old."""
    active, lives, broken = [], [], {}
    for born, until, price, kind in sorted(levels):
        first = int(np.searchsorted(b["close_t"], born, side="right"))
        if first < 1 or first >= len(b["c"]):
            continue
        level, near = Life(first, until, price, kind), 0.15 * atr_h1[first - 1]
        still = []
        for old in active:
            if old.end <= first:
                continue
            if old.kind == kind and abs(old.price - price) < near:
                old.end, level.until = first, max(level.until, old.until)
                broken.pop(id(old), None)
            else:
                still.append(old)
        last = int(np.searchsorted(b["close_t"], level.until, side="right"))
        beyond = (b["c"][first:last] - price) * kind > 0.1 * atr_h1[first:last]
        if beyond.any():
            level.end = first + int(beyond.argmax())
            broken[id(level)] = level.end
        else:
            level.end = last
        active = [*still, level]
        lives.append(level)
    return [(x, broken.get(id(x))) for x in lives]


# --- entries: (minute, side, stop distance, how often the level held before, fill price or nan)


def from_closed_bars(market, b, lives):
    """Rejections, confirmations and retests on one timeframe."""
    o_t, h, low, c = b["close_t"], b["h"], b["l"], b["c"]
    a15, a1 = market.at("atr_m15", o_t), market.at("atr_h1", o_t)
    size = np.maximum(h - low, 1e-12)
    minutes_per_bar = int(np.median(np.diff(o_t[:1000])) // 60)
    found = {"tolak": [], "konfirmasi": [], "retest": []}
    for x, broken_at in lives:
        side, first, end = -x.kind, x.first, x.end
        s = slice(first, end)
        hold, before = (c[s] - x.price) * side, (c[first - 1 : end - 1] - x.price) * side
        reach = low[s] - x.price if side > 0 else x.price - h[s]
        good = (c[s] - low[s] if side > 0 else h[s] - c[s]) / size[s] >= 0.6
        touches = np.flatnonzero((reach <= 0.1 * a1[s]) & (hold > 0) & (before > 0) & good)
        away, last, held = np.flatnonzero(hold > 0.5 * a1[s]), None, 0
        for k in touches:
            if last is not None and np.searchsorted(away, k) == np.searchsorted(away, last, side="right"):
                continue  # it never left the level
            i, last = first + int(k), k
            distance = hold[k] - min(reach[k], 0.0) + 0.25 * a15[i]
            found["tolak"].append((i, side, distance, held))
            tip = h[i] if side > 0 else low[i]
            for j in range(i + 1, min(i + 4, end)):
                if (c[j] - x.price) * side < 0:
                    break
                if (c[j] - tip) * side > 0:
                    worst = low[i : j + 1].min() if side > 0 else h[i : j + 1].max()
                    found["konfirmasi"].append((j, side, (c[j] - worst) * side + 0.25 * a15[j], held))
                    break
            held += 1
        if broken_at is not None:
            s = slice(broken_at + 2, broken_at + 1440 // minutes_per_bar + 1)
            beyond = (c[s] - x.price) * x.kind
            returned = np.flatnonzero(beyond < -0.3 * a1[s])
            reach = low[s] - x.price if x.kind > 0 else x.price - h[s]
            good = (c[s] - low[s] if x.kind > 0 else h[s] - c[s]) / size[s] >= 0.6
            back = np.flatnonzero((reach <= 0.1 * a1[s]) & (beyond > 0) & good)
            if back.size and not (returned.size and returned[0] < back[0]):
                k, i = back[0], broken_at + 2 + int(back[0])
                found["retest"].append((i, x.kind, beyond[k] - min(reach[k], 0.0) + 0.25 * a15[i], held))
    return {name: _to_minutes(market, rows, o_t, a15, a1) for name, rows in found.items()}


def _to_minutes(market, rows, close_t, a15, a1):
    bar, side, distance, held = (np.array(x) for x in zip(*rows, strict=True))
    distance = np.maximum(distance, 1.5 * a15[bar])
    minute = np.searchsorted(market.t, close_t[bar])
    ok = (distance < 3 * a1[bar]) & (minute < len(market.t) - 1)
    ok[ok] = market.t[minute[ok]] - close_t[bar[ok]] <= 120  # the market must still be trading
    return _one_per_minute(minute[ok], side[ok], distance[ok], held[ok], np.full(ok.sum(), np.nan))


def _one_per_minute(minute, side, distance, held, fill):
    """Two levels in the same bar are one trade. Levels that point in opposite directions cancel each other."""
    d = pd.DataFrame({"minute": minute, "side": side, "distance": distance, "held": held, "fill": fill})
    both = d.groupby("minute").side.transform("nunique") > 1
    d = (
        d[~both]
        .groupby("minute", as_index=False)
        .agg({"side": "first", "distance": "max", "held": "max", "fill": "first"})
    )
    return {name: d[name].to_numpy() for name in d}


def limit_orders(market, b, lives, bps):
    """A resting order on the level. It is filled in the first minute that trades through it."""
    close_t, h, low, c = b["close_t"], b["h"], b["l"], b["c"]
    a15, a1, rows = market.at("atr_m15", close_t), market.at("atr_h1", close_t), []
    for x, broken_at in lives:
        side, first, end = -x.kind, x.first, x.end + (broken_at is not None)
        s = slice(first, end)
        before = (c[first - 1 : end - 1] - x.price) * side
        reach = low[s] - x.price if side > 0 else x.price - h[s]
        away, last, held = np.flatnonzero((c[s] - x.price) * side > 0.5 * a1[s]), None, 0
        for k in np.flatnonzero((reach <= 0) & (before > 0)):
            if last is not None and np.searchsorted(away, k) == np.searchsorted(away, last, side="right"):
                continue
            i = first + int(k)
            lo, hi = np.searchsorted(market.t, (close_t[i] - 900, close_t[i]))
            spread = x.price * bps / 1e4
            through = market.l[lo:hi] + spread <= x.price if side > 0 else market.h[lo:hi] >= x.price
            if not through.any():
                continue
            rows.append((lo + int(through.argmax()), side, 1.5 * a15[i - 1], held, x.price))
            held, last = held + 1, k
    minute, side, distance, held, fill = (np.array(x) for x in zip(*rows, strict=True))
    return _one_per_minute(minute, side, distance, held, fill)


# --- trades


def next_level(market, lives, close_t, x, fill, risk):
    """Distance in R to the nearest level on the other side that is at least 1R away, or nan."""
    born = close_t[[life.first for life, _ in lives]]
    ended = close_t[np.minimum([life.end for life, _ in lives], len(close_t) - 1)]
    price, kind = np.array([life.price for life, _ in lives]), np.array([life.kind for life, _ in lives])
    order = np.argsort(born, kind="stable")
    born, ended, price, kind = born[order], ended[order], price[order], kind[order]
    now, room = market.t[x["minute"]], np.full(len(fill), np.nan)
    lo, hi = np.searchsorted(born, now - 31 * DAY), np.searchsorted(born, now)
    for i in range(len(fill)):
        s = slice(lo[i], hi[i])
        ahead = (price[s] - fill[i]) * x["side"][i] / risk[i]
        ahead = ahead[(ended[s] > now[i]) & (kind[s] == x["side"][i]) & (ahead >= 1)]
        if ahead.size:
            room[i] = ahead.min()
    return room


def walk(m, start, side, fill, risk, spread, flat, resting, room):
    """Follow all trades at once, minute by minute. Returns {claim: (result in R, minute of the exit)}."""
    n, long = len(start), side > 0
    slip = SLIP * spread / risk
    goals = {f"TP {k}R": np.full(n, k) for k in TARGETS} | {"SNR depan": np.where(np.isnan(room), np.inf, room)}
    trails = {f"ikuti {a}R/{b}R": (a, b) for a, b in TRAILS}
    result = {name: np.full(n, np.nan) for name in (*goals, *trails, "jam tutup")}
    left = {name: np.zeros(n, np.int64) for name in result}
    best, open_ = np.zeros(n), np.arange(n)

    def done(name, who, r, minute):
        fresh = np.isnan(result[name][who])
        result[name][who[fresh]], left[name][who[fresh]] = r[fresh], minute[fresh]

    step = 0
    while open_.size:
        i = start[open_] + step
        over = i >= flat[open_]
        if over.any():
            who, end = open_[over], flat[open_[over]]
            price = np.where(long[who], m.o[end] - fill[who], fill[who] - m.o[end] - spread[who]) / risk[who]
            for name in result:
                done(name, who, price - slip[who], end)
            open_, i = open_[~over], i[~over]
            if not open_.size:
                break
        k, up = open_, long[open_]
        first = np.where(up, m.o[i] - fill[k], fill[k] - m.o[i] - spread[k]) / risk[k]
        good = np.where(up, m.h[i] - fill[k], fill[k] - m.l[i] - spread[k]) / risk[k]
        bad = np.where(up, m.l[i] - fill[k], fill[k] - m.h[i] - spread[k]) / risk[k]
        if step == 0:
            first = np.zeros(len(k))
            good = np.where(resting[k], -np.inf, good)  # was the high before or after the fill? Assume before
        for name, (begin, distance) in trails.items():
            line = np.where(best[k] >= begin, best[k] - distance, -1.0)
            hit = bad <= line
            done(name, k[hit], (np.minimum(line, first) - slip[k])[hit], i[hit])
        stopped = bad <= -1
        for name, goal in goals.items():
            hit = (good >= goal[k]) & ~stopped
            done(name, k[hit], goal[k][hit], i[hit])
        if stopped.any():
            who, r = k[stopped], (np.minimum(-1.0, first) - slip[k])[stopped]
            for name in result:
                done(name, who, r, i[stopped])
        best[k] = np.maximum(best[k], good)
        open_ = k[~stopped]
        step += 1
    return {name: (result[name], left[name]) for name in result}


def one_at_a_time(start, end):
    keep, busy = np.zeros(len(start), bool), -1
    for i, (a, b) in enumerate(zip(start.tolist(), end.tolist(), strict=True)):
        if a > busy:
            keep[i], busy = True, b
    return keep


def measure(r, extra, when, last_year):
    """Averages in R. `extra` is what half of the costs more would take away."""
    n, mean = len(r), r.mean()
    day = when // DAY
    first = np.flatnonzero(np.r_[True, np.diff(day) != 0])
    count = np.diff(np.r_[first, n])
    spread_of_days = np.sqrt(((np.add.reduceat(r, first) - mean * count) ** 2).sum()) / n
    early, year = when < 1_640_995_200, when >= last_year
    part = lambda x: float(x.mean()) if len(x) else np.nan  # noqa: E731
    return {
        "trade": n,
        "menang": (r > 0).mean(),
        "rata_r": mean,
        "r_18_21": part(r[early]),
        "r_22_26": part(r[~early]),
        "r_12_bulan": part(r[year]),
        "stres_18_21": part((r - extra)[early]),
        "stres_22_26": part((r - extra)[~early]),
        "t": mean / spread_of_days if spread_of_days else 0.0,
    }


def trades(m, bps, wanted=None):
    """Every combination with its trades: (names, entry times, results in R, what half of the costs more would take).

    `wanted` limits the work to some (level, entry) pairs.
    """
    h1, quarters, fives = m.bars(60), m.bars(15), m.bars(5)
    families = {"biasa": swings(h1, 10 * DAY) + day_levels(m), "besar": swings(m.bars(240), 30 * DAY)}
    for family, levels in families.items():
        if wanted and family not in {FAMILY[level] for level, _ in wanted}:
            continue
        lives = {
            n: live_through(levels, b, m.at("atr_h1", b["close_t"])) for n, b in (("M15", quarters), ("M5", fives))
        }
        entries = {}
        for frame, b in (("M15", quarters), ("M5", fives)):
            entries |= {f"{k} {frame}": v for k, v in from_closed_bars(m, b, lives[frame]).items()}
        entries["langsung"] = limit_orders(m, quarters, lives["M15"], bps)
        for entry, x in entries.items():
            if wanted and entry not in {name for level, name in wanted if FAMILY[level] == family}:
                continue
            now = m.t[x["minute"]]
            minute, _, close = new_york(now)
            flat = np.searchsorted(m.t, close)
            weekday = (
                pd.to_datetime(close, unit="s", utc=True).tz_convert("America/New_York").day_of_week.to_numpy() < 5
            )
            ok = (now >= START) & weekday & (flat < len(m.t)) & (close - now >= 1800)
            ok &= (minute < 900) | (minute >= 1110)  # like engine B: no entries between 15:00 and 18:30 New York
            x, flat, now = {k: v[ok] for k, v in x.items()}, flat[ok], now[ok]
            gap, price = m.at("gap", now), m.o[x["minute"]]
            resting = ~np.isnan(x["fill"])
            spread = np.where(resting, x["fill"], price) * bps / 1e4
            market_fill = np.where(x["side"] > 0, price + (1 + SLIP) * spread, price - SLIP * spread)
            fill = np.where(resting, x["fill"], market_fill)
            for stop, times in (("dekat", 1), ("jauh", 2)):
                risk = x["distance"] * times + np.where(resting, 0.0, (1 + SLIP) * spread)
                room = next_level(m, lives["M15"], quarters["close_t"], x, fill, risk)
                claims = walk(m, x["minute"], x["side"], fill, risk, spread, flat, resting, room)
                extra = 0.5 * (1 + 2 * SLIP) * spread / risk
                everything = np.ones(len(now), bool)
                strengths = (
                    {"besar": everything} if family == "besar" else {"biasa": everything, "kuat": x["held"] >= 1}
                )
                for level, strong in strengths.items():
                    filters = {
                        "semua": strong,
                        "searah tren": strong & (np.sign(gap) == x["side"]),
                        "datar": strong & (np.abs(gap) < 1),
                    }
                    for filter_, chosen in filters.items():
                        for claim, (r, end) in claims.items():
                            at = np.flatnonzero(chosen & ~np.isnan(room) if claim == "SNR depan" else chosen)
                            at = at[one_at_a_time(x["minute"][at], end[at])]
                            if len(at) > 1:
                                yield (level, entry, stop, claim, filter_), now[at], r[at], extra[at]


def study(name, bps, files):
    """All combinations on one market, judged by rules 1 to 3."""
    m = Market(read(files))
    weekdays = len(np.unique(new_york(np.arange(max(START, m.t[0]), m.t[-1], DAY))[1])) * 5 / 7
    rows = [
        dict(zip(NAMES, names, strict=True))
        | {"per_hari": len(r) / weekdays}
        | measure(r, extra, now, m.t[-1] - 365 * DAY)
        for names, now, r, extra in trades(m, bps)
    ]
    table = pd.DataFrame(rows)
    table["lulus_1_3"] = (
        (table.trade >= 300)
        & (table[["stres_18_21", "stres_22_26"]].min(axis=1) > 0)
        & (table.t >= 3.5)
        & (table.r_12_bulan > 0)
    )
    table.round(4).to_csv(HERE / "results" / f"snr_klaim_{name}.csv", index=False)
    return table


def one_coin(job):
    coin, files, wanted = job
    pairs = {(level, entry) for level, entry, *_ in wanted}
    found = [
        pd.DataFrame({"kombinasi": " | ".join(names), "koin": coin, "waktu": now, "r": r})
        for names, now, r, _ in trades(Market(read(files)), 0.0, pairs)
        if names in wanted
    ]
    return pd.concat(found) if found else pd.DataFrame()


def confirm(files):
    """Rule 4: what passed on Bitcoin, on coins that were not used to pick it, before costs. The idea goes along."""
    table = pd.read_csv(HERE / "results" / "snr_klaim_BTC.csv")
    wanted = {tuple(row) for row in table[table.lulus_1_3][list(NAMES)].itertuples(index=False)} | set(IDEA)
    coins = {}
    for file in files:
        coins.setdefault(Path(file).name.split("USDT")[0], []).append(file)
    with ProcessPoolExecutor(3) as pool:
        every = pd.concat(pool.map(one_coin, [(coin, group, wanted) for coin, group in coins.items()]))
    rows = []
    for combination, part in every.groupby("kombinasi"):
        for coin, x in [*part.groupby("koin"), ("SEMUA", part)]:
            x = x.sort_values("waktu")
            rows.append(
                {"kombinasi": combination, "koin": coin} | measure(x.r.to_numpy(), 0.0, x.waktu.to_numpy(), NEVER)
            )
    keep = ["kombinasi", "koin", "trade", "menang", "rata_r", "r_18_21", "r_22_26", "t"]
    result = pd.DataFrame(rows)[keep]
    result.round(4).to_csv(HERE / "results" / "snr_klaim_koin_lain.csv", index=False)
    return result


def books():
    """What a year brings, in R: the live book, only its SNR engine, and both with the rules from this file."""
    golden = pd.read_csv(HERE / "golden" / "BTC.csv.gz")
    golden = golden[golden.entry_time >= START]
    files = sorted((HERE.parent / "data" / "minutes").glob("BTCUSDT-*.parquet"))
    market = Market(read(files))
    days = np.arange(START // DAY, market.t[-1] // DAY + 1)

    def daily(when, r):
        return pd.Series(r).groupby(np.asarray(when) // DAY).sum().reindex(days, fill_value=0.0)

    a, b = (daily(x.entry_time, x.r.to_numpy()) for x in (golden[golden.engine == e] for e in "AB"))
    found = {
        names: daily(now, r)
        for names, now, r, _ in trades(market, SPREAD["BTC"], {PASSED[:2], IDEA[0][:2]})
        if names in (PASSED, ALMOST, *IDEA)
    }
    rows = {"A dan B, bot sekarang": a + b, "B saja, SNR tembus": b}
    rows |= {f"pantulan M15, {names[3]}": found[names] for names in IDEA}
    rows |= {"retest M5, TP 0.5R (mesin D)": found[PASSED], "A, B, dan mesin D": a + b + found[PASSED]}
    rows |= {"retest M5, jam tutup": found[ALMOST], "A, B, dan retest M5 jam tutup": a + b + found[ALMOST]}
    table = pd.DataFrame(
        {
            "buku": name,
            "r_per_tahun": x.sum() / len(days) * 365.25,
            "turun_terdalam": (x.cumsum().cummax() - x.cumsum()).max(),
            "r_12_bulan": x.iloc[-365:].sum(),
            "korelasi_dengan_AB": x.corr(a + b),
        }
        for name, x in rows.items()
    )
    table.round(3).to_csv(HERE / "results" / "snr_klaim_buku.csv", index=False)
    return table


if __name__ == "__main__":
    pd.set_option("display.width", 260, "display.max_rows", 500, "display.max_columns", 30)
    given = sys.argv[1:]
    if given[0] == "LAIN":
        print(confirm(given[1:]).round(3).to_string(index=False))
    elif given[0] == "BUKU":
        print(books().round(2).to_string(index=False))
    else:
        coin = given[0].upper()
        paths = given[2:] or sorted((HERE.parent / "data" / "minutes").glob(f"{coin}USDT-*.parquet"))
        result = study(coin, float(given[1]) if len(given) > 1 else SPREAD[coin], paths)
        print(coin, len(result), "kombinasi, lulus syarat 1 sampai 3:", int(result.lulus_1_3.sum()))
        print(result.sort_values("t", ascending=False).head(12).round(3).to_string(index=False))
