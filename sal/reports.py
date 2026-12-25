"""Turns the journal into numbers and CSV files. The wording lives in sal/notify/cards.py."""

from __future__ import annotations

import csv
from collections import Counter
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import timedelta
from pathlib import Path

from sal.core import clock
from sal.core.engines import ENGINES
from sal.runtime.journal import Journal, TradeRow


@dataclass(frozen=True)
class Tally:
    trades: int = 0
    wins: int = 0
    r: float = 0.0
    profit: float = 0.0

    @classmethod
    def of(cls, trades: Iterable[TradeRow]) -> Tally:
        rows = list(trades)
        return cls(
            trades=len(rows),
            wins=sum((t.profit or 0) > 0 for t in rows),
            r=sum(t.r or 0 for t in rows),
            profit=sum(t.profit or 0 for t in rows),
        )


@dataclass(frozen=True)
class Period:
    """Everything the reports show about one or more trading days."""

    first_day: int
    last_day: int
    total: Tally
    engines: dict[tuple[str, str], Tally]  # (symbol, engine) -> real trades
    paper: dict[tuple[str, str], tuple[int, float]]  # (symbol, engine) -> (trades, R) according to the rules
    signals: int
    entered: int
    not_entered: dict[str, int]  # reason -> count
    equity_start: float | None
    equity_end: float | None
    max_drawdown: float
    matched: int
    missing: int
    extra: int
    slippage: list[float] = field(default_factory=list)  # entry slippage per trade, in R
    stop_slips: list[float] = field(default_factory=list)  # how far behind the stop it was closed, in R
    gaps: list[float] = field(default_factory=list)  # real result minus paper result of the same trade, in R
    trades: list[TradeRow] = field(default_factory=list)
    verdicts: list[dict] = field(default_factory=list)  # what the AI said, with the result of the rules


def summarize(journal: Journal, first_day: int, last_day: int) -> Period:
    start, end = clock.trading_day_start(first_day), clock.trading_day_start(last_day + 1)
    closed = journal.closed(start, end)
    engines: dict[tuple[str, str], list[TradeRow]] = {}
    for trade in closed:
        engines.setdefault((trade.symbol, trade.engine), []).append(trade)
    paper: dict[tuple[str, str], list[float]] = {}
    expected: dict[tuple[str, str, int], float] = {}
    for row in journal.paper(first_day, last_day):
        paper.setdefault((row["symbol"], row["engine"]), []).append(row["r"])
        expected[row["symbol"], row["engine"], row["signal_time"]] = row["r"]
    signals = journal.signals(start, end)
    times = {s["id"]: s["time"] for s in signals}
    pairs = [(t.r, expected.get((t.symbol, t.engine, times.get(t.signal_id)))) for t in closed]
    checks = journal.checks(first_day, last_day)
    before, during = journal.equity(start - 7 * clock.DAY, start), journal.equity(start, end)
    opening = before[-1] if before else (during[0] if during else None)
    closing = during[-1] if during else opening
    keys = sorted(engines, key=lambda key: (key[0], ENGINES.index(key[1]) if key[1] in ENGINES else 9))
    return Period(
        first_day=first_day,
        last_day=last_day,
        total=Tally.of(closed),
        engines={key: Tally.of(engines[key]) for key in keys},
        paper={key: (len(rs), sum(rs)) for key, rs in sorted(paper.items())},
        signals=len(signals),
        entered=sum(s["decision"] == "entered" for s in signals),
        not_entered=not_entered(signals),
        equity_start=opening["equity"] if opening else None,
        equity_end=closing["equity"] if closing else None,
        max_drawdown=max((row["drawdown"] for row in during), default=0.0),
        matched=sum(c["matched"] for c in checks),
        missing=sum(c["missing"] for c in checks),
        extra=sum(c["extra"] for c in checks),
        slippage=[slip for trade in closed if (slip := entry_slippage(trade)) is not None],
        stop_slips=[slip for trade in closed if (slip := stop_slippage(trade)) is not None],
        gaps=[real - paper_r for real, paper_r in pairs if real is not None and paper_r is not None],
        trades=closed,
        verdicts=journal.verdicts(start, end),
    )


def not_entered(signals: list[dict]) -> dict[str, int]:
    """Why signals did not become a trade, the most common reason first."""
    return dict(Counter(s["reason"] for s in signals if s["decision"] in ("skipped", "missed")).most_common())


def entry_slippage(trade: TradeRow) -> float | None:
    """How much worse the fill was than the quote, in R. Positive is worse."""
    if trade.entry_price is None or not trade.distance:
        return None
    return (trade.entry_price - trade.wanted_price) * trade.side / trade.distance


def stop_slippage(trade: TradeRow) -> float | None:
    """How far behind its stop a position was closed, in R. None when the stop did not close it."""
    if trade.exit_reason != "stop" or trade.exit_price is None or trade.entry_price is None:
        return None
    width = abs(trade.entry_price - trade.stop)
    return (trade.stop - trade.exit_price) * trade.side / width if width else None


# Result of a whole day in R -> how many days a month end there or lower. Engines A and B on BTCUSD, 2018-2026,
# counted in research/golden/BTC.csv.gz.
BAD_DAYS = ((-4.4, 0.08), (-3.9, 0.4), (-2.9, 2), (-1.9, 6), (-0.9, 10))


def bad_days(trades: list[TradeRow]) -> float | None:
    """Days per month with a result this bad or worse. None for a day that is not bad, or that had other engines."""
    if any(t.symbol != "BTCUSD" or t.engine not in ("A", "B") for t in trades):
        return None
    r = sum(t.r or 0.0 for t in trades)
    return next((days for limit, days in BAD_DAYS if r <= limit), None)


def daily_rows(journal: Journal, first_day: int, last_day: int) -> list[tuple[int, Tally]]:
    rows = []
    for day in range(first_day, last_day + 1):
        start, end = clock.trading_day_start(day), clock.trading_day_start(day + 1)
        rows.append((day, Tally.of(journal.closed(start, end))))
    return rows


# Weeks -> (5% line, 1% line): how low A + B on BTCUSD may go by plain bad luck, in R.
# From research/results/batas_wajar_AB.csv, explained in docs/PLAN.md section 10.
NORMAL_RANGE = {4: (-15, -23), 8: (-18, -31), 13: (-17, -34), 26: (-9, -34), 52: (21, -16)}


@dataclass(frozen=True)
class Health:
    weeks: int
    trades: int
    r: float
    state: str  # "ok", "check" or "stop"


def health(journal: Journal, last_day: int) -> list[Health]:
    """Is the result of the two main engines still explainable by bad luck? Only for periods the bot has completed."""
    first_start = journal.get("first_start")
    found: list[Health] = []
    for weeks, (check, stop) in NORMAL_RANGE.items():
        start = clock.trading_day_start(last_day + 1 - 7 * weeks)
        if first_start is None or first_start > start + clock.DAY:
            break
        trades = journal.closed(start, clock.trading_day_start(last_day + 1))
        rows = [t.r or 0.0 for t in trades if t.symbol == "BTCUSD" and t.engine in ("A", "B")]
        if rows:
            r = sum(rows)
            found.append(Health(weeks, len(rows), r, "stop" if r < stop else "check" if r < check else "ok"))
    return found


def last_finished_day(now: int) -> int:
    return clock.trading_day(now) - 1


def week_of(day: int) -> tuple[int, int]:
    """Monday to Sunday of the week that contains this trading day."""
    monday = day - clock.day_label(day).weekday()
    return monday, monday + 6


def month_of(day: int) -> tuple[int, int]:
    first = clock.day_label(day).replace(day=1)
    following = (first + timedelta(days=32)).replace(day=1)
    return clock.day_number(first), clock.day_number(following) - 1


# --- CSV files


def export_csv(journal: Journal, folder: Path) -> list[Path]:
    """profit_harian.csv, trades.csv, signals.csv, paper.csv and, when the AI was asked, ai.csv. Ready for Excel."""
    folder.mkdir(parents=True, exist_ok=True)
    trades = journal.closed()
    files = [
        write_csv(folder / "trades.csv", [_trade_line(t) for t in trades]),
        write_csv(folder / "signals.csv", [_signal_line(s) for s in journal.signals(0, 1 << 40)]),
        write_csv(folder / "paper.csv", [_paper_line(p) for p in journal.paper(0, 1 << 40)]),
    ]
    verdicts = journal.verdicts(0, 1 << 40)
    if verdicts:
        files.append(write_csv(folder / "ai.csv", [_verdict_line(v) for v in verdicts]))
    if trades:
        first, last = clock.trading_day(trades[0].exit_time), clock.trading_day(trades[-1].exit_time)
        total, lines = 0.0, []
        for day, tally in daily_rows(journal, first, last):
            total += tally.profit
            lines.append(
                {
                    "tanggal": clock.day_label(day).isoformat(),
                    "trade": tally.trades,
                    "menang": tally.wins,
                    "r": round(tally.r, 3),
                    "profit": round(tally.profit, 2),
                    "profit_kumulatif": round(total, 2),
                }
            )
        files.insert(0, write_csv(folder / "profit_harian.csv", lines))
    return files


def write_csv(path: Path, lines: list[dict]) -> Path:
    # utf-8-sig so that Excel shows the text correctly
    with open(path, "w", newline="", encoding="utf-8-sig") as file:
        if lines:
            writer = csv.DictWriter(file, fieldnames=list(lines[0]))
            writer.writeheader()
            writer.writerows(lines)
    return path


def _wib(ts: int | None) -> str:
    return "" if ts is None else f"{clock.jakarta(ts):%Y-%m-%d %H:%M:%S}"


def _trade_line(t: TradeRow) -> dict:
    line = asdict(t)
    for name in ("created_at", "flat_at", "entry_time", "exit_time"):
        line[name] = _wib(line[name])
    line["side"] = "beli" if t.side > 0 else "jual"
    return line


def _signal_line(s: dict) -> dict:
    return {**s, "time": _wib(s["time"]), "seen_at": _wib(s["seen_at"]), "side": "beli" if s["side"] > 0 else "jual"}


def _verdict_line(v: dict) -> dict:
    answer = {1: "setuju", 0: "tolak"}.get(v["approve"], "tidak menjawab")
    return {**v, "time": _wib(v["time"]), "side": "beli" if v["side"] > 0 else "jual", "approve": answer}


def _paper_line(p: dict) -> dict:
    line = {**p, "day": clock.day_label(p["day"]).isoformat(), "side": "beli" if p["side"] > 0 else "jual"}
    return {**line, **{name: _wib(p[name]) for name in ("signal_time", "entry_time", "exit_time")}}
