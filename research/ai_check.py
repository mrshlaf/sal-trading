"""Ask the AI about recorded signals and compare its yes and no with what the rules earned afterwards.

Usage: python research/ai_check.py 30      (number of signals, about 1 to 2 rupiah each)
Needs NUSAGATE_KEY in the environment. Uses the BTC prices in tests/data. Writes results/ai_check.csv
"""

import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sal.backtest.run import trade_signals
from sal.config import Ai
from sal.core.engines import SignalStream
from sal.data.minutes import Minutes
from sal.reports import write_csv
from sal.runtime.advisor import MIN_BARS, Advisor, facts

HERE = Path(__file__).parent
SPREAD_BPS = 1.358


def questions(minutes: Minutes) -> list[tuple]:
    """(trade, facts) for every A and B trade of the recording, with only what was known at that moment."""
    stream, bars, asked, signals = SignalStream("BTCUSD"), [], {}, []
    for bar in minutes.quarters():
        bars.append(bar)
        for s in stream.on_bar(bar):
            signals.append(s)
            spread = bar.close * SPREAD_BPS / 1e4
            asked[s.engine, s.time] = facts(s, bars[-MIN_BARS:], stream.outlook(s.time), spread, s.time)
    trades = trade_signals(signals, minutes, SPREAD_BPS, engines="AB")
    return [(t, asked[t.engine, t.signal_time]) for t in trades]


if __name__ == "__main__":
    key = os.environ.get("NUSAGATE_KEY")
    if not key or len(sys.argv) != 2:
        sys.exit(__doc__)
    found = questions(Minutes.read(HERE.parent / "tests" / "data" / "btc-2026-09-20.csv.gz"))
    count = min(int(sys.argv[1]), len(found))
    chosen = [found[i * len(found) // count] for i in range(count)]  # evenly spread over the recording
    advisor = Advisor(Ai(), key)
    with ThreadPoolExecutor(4) as pool:
        verdicts = list(pool.map(lambda pair: advisor.judge(pair[1]), chosen))
    lines = [
        {
            **{"time": t.signal_time, "engine": t.engine, "trigger": t.trigger, "side": t.side, "r": round(t.r, 3)},
            **{"approve": v.approve, "confidence": v.confidence, "cost": v.cost, "seconds": round(v.seconds, 2)},
            "reason": v.reason,
        }
        for (t, _), v in zip(chosen, verdicts, strict=True)
    ]
    write_csv(HERE / "results" / "ai_check.csv", lines)
    for answer in (True, False, None):
        rs = [line["r"] for line in lines if line["approve"] is answer]
        average = f"{sum(rs) / len(rs):+.3f}R per trade" if rs else "-"
        print(f"approve={answer}: {len(rs)} signals, {sum(rs):+.2f}R, {average}")
    slowest = max(v.seconds for v in verdicts)
    print(f"cost Rp{sum(v.cost for v in verdicts):.0f}, slowest answer {slowest:.1f}s")
