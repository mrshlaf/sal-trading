"""Run the bot's own engines over the full history and compare every trade with an independent implementation.

Engines A, B and C are compared with the golden files of reference_engine.py, engine D with snr_claim.py.

Usage: python research/check_parity.py BTC        (or ETH)
Needs the prices first:  sal download BTCUSDT 2018-01 2021-12  and  sal download BTCUSDT 2022-01 2026-11
"""

import csv
import gzip
import sys
import time
from pathlib import Path

from sal.backtest.run import backtest, find_retests, trade_signals
from sal.core.bars import merge
from sal.core.retest import FIVE
from sal.data.minutes import Minutes

HERE = Path(__file__).parent
TOLERANCE = 1e-6
SPREAD_BPS = {"BTC": 1.358, "ETH": 6.4}  # what the golden files were made with


def compare(golden_path, trades, since=0):
    """Differences between a golden file and our trades that entered at or after `since`."""
    with gzip.open(golden_path, "rt") as file:
        golden = {(r["engine"], int(r["entry_time"])): r for r in csv.DictReader(file) if int(r["entry_time"]) >= since}
    ours = {(t.engine, t.entry_time): t for t in trades if t.entry_time >= since}
    problems = [f"missing {key}" for key in golden.keys() - ours.keys()]
    problems += [f"extra {key}" for key in ours.keys() - golden.keys()]
    for key in golden.keys() & ours.keys():
        g, t = golden[key], ours[key]
        expected = (g["trigger"], g["side"], g["with_trend"] == "True", int(g["exit_time"]), g["exit_reason"])
        same = expected == (t.trigger, "buy" if t.side > 0 else "sell", t.with_trend, t.exit_time, t.exit_reason)
        close = all(
            abs(float(g[name]) - getattr(t, name)) <= TOLERANCE * max(1, abs(getattr(t, name)))
            for name in ("entry_price", "stop", "distance", "exit_price", "r", "r_stress")
        )
        if not (same and close):
            problems.append(f"different {key}: {g} / {t}")
    return len(golden), len(ours), problems


def compare_retests(frame, minutes, spread_bps, since=0):
    """The same for engine D. Its reference is worked out on the spot from the same prices."""
    import snr_claim

    found = snr_claim.trades(snr_claim.Market(frame), spread_bps, {snr_claim.PASSED[:2]})
    times, results = next((now, r) for names, now, r, _ in found if names == snr_claim.PASSED)
    reference = {t: r for t, r in zip(times.tolist(), results.tolist(), strict=True) if t >= since}
    signals = find_retests("X", list(minutes.quarters()), merge(minutes.bars(), FIVE))
    since = max(since, snr_claim.START)
    ours = {t.entry_time: t.r for t in trade_signals(signals, minutes, spread_bps) if t.entry_time >= since}
    problems = [f"missing D {t}" for t in reference.keys() - ours.keys()]
    problems += [f"extra D {t}" for t in ours.keys() - reference.keys()]
    both = reference.keys() & ours.keys()
    problems += [f"different D {t}" for t in both if abs(reference[t] - ours[t]) > TOLERANCE]
    return len(reference), len(ours), problems


if __name__ == "__main__":
    coin = sys.argv[1].upper() if len(sys.argv) == 2 else ""
    if coin not in SPREAD_BPS:
        sys.exit(__doc__)
    files = sorted((HERE.parent / "data" / "minutes").glob(f"{coin}USDT-*.parquet"))
    if not files:
        sys.exit(__doc__)
    began = time.time()
    minutes = Minutes.read(*files)
    loaded = time.time()
    found = backtest(f"{coin}USD", minutes, SPREAD_BPS[coin])
    expected, got, problems = compare(HERE / "golden" / f"{coin}.csv.gz", found)
    print(f"{coin}: reference {expected} trades, bot {got}, {len(problems)} differences")
    print(f"read {loaded - began:.0f}s, backtest {time.time() - loaded:.0f}s")
    from snr_claim import read

    began = time.time()
    expected, got, retests = compare_retests(read(files), minutes, SPREAD_BPS[coin])
    print(f"{coin} engine D: reference {expected} trades, bot {got}, {len(retests)} differences")
    print(f"backtest {time.time() - began:.0f}s")
    problems += retests
    for line in sorted(problems)[:20]:
        print("  ", line)
    sys.exit(bool(problems))
