"""Backtest tables for the terminal."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from math import sqrt
from statistics import fmean, median, pstdev

from sal.backtest.account import run_account
from sal.backtest.run import Trade
from sal.core import clock
from sal.core.engines import ENGINE_NAMES
from sal.core.risk import Limits


def day_t_value(trades: list[Trade]) -> float:
    """t-statistic of the average R. Trades of one day move together, so whole days are resampled units."""
    if len(trades) < 2:
        return 0.0
    mean = fmean(t.r for t in trades)
    days: dict[int, float] = defaultdict(float)
    for t in trades:
        days[t.entry_time // clock.DAY] += t.r - mean
    spread = sqrt(sum(x * x for x in days.values()))
    return mean * len(trades) / spread if spread else 0.0


def sharpe(trades: list[Trade]) -> float:
    days: dict[int, float] = defaultdict(float)
    for t in trades:
        days[t.entry_time // clock.DAY] += t.r
    if not days:
        return 0.0
    values = [days.get(day, 0.0) for day in range(min(days), max(days) + 1)]
    deviation = pstdev(values)
    return fmean(values) / deviation * sqrt(365) if deviation else 0.0


def table(trades: list[Trade], label: Callable[[Trade], str]) -> str:
    groups: dict[str, list[Trade]] = defaultdict(list)
    for t in trades:
        groups[label(t)].append(t)
    lines = [f"{'':<20}{'trade':>7}{'/hari':>7}{'menang':>8}{'R/trade':>9}{'t':>6}{'R stres':>9}{'total R':>9}"]
    for name in sorted(groups):
        rows = groups[name]
        weekdays = max(1, (rows[-1].entry_time - rows[0].entry_time) / clock.DAY * 5 / 7)
        lines.append(
            f"{name:<20}{len(rows):>7}{len(rows) / weekdays:>7.2f}{sum(t.r > 0 for t in rows) / len(rows):>8.0%}"
            f"{fmean(t.r for t in rows):>+9.3f}{day_t_value(rows):>6.1f}{fmean(t.r_stress for t in rows):>+9.3f}"
            f"{sum(t.r for t in rows):>+9.1f}"
        )
    return "\n".join(lines)


def full_report(
    trades: list[Trade], engines: Iterable[str], balance: float, limits: Limits, currency: str = "USC"
) -> str:
    chosen = [t for t in trades if t.engine in set(engines)]
    if not chosen:
        return "Tidak ada trade."
    parts = [
        table(trades, lambda t: f"{t.engine} {ENGINE_NAMES[t.engine]}"),
        f"\nGabungan {'+'.join(engines)}, Sharpe {sharpe(chosen):.2f}\n",
        table(chosen, lambda t: f"{clock.jakarta(t.entry_time):%Y}"),
    ]
    for name, stress in (("biasa", False), ("biaya 1,5x dan telat 1 menit", True)):
        x = run_account(chosen, balance, limits, stress=stress)
        months = sorted(x.months.values())
        skipped = ", ".join(f"{k} {v}" for k, v in x.skipped.items()) or "tidak ada"
        brake = f"{clock.jakarta(x.halted_at):%d-%m-%Y}" if x.halted_at else "tidak pernah"
        parts.append(
            f"\nModal {balance:,.0f} USC, risiko {limits.risk_per_trade:.2%} per trade ({name})\n"
            f"  akhir {x.final:,.0f} USC, drawdown terdalam {x.max_drawdown:.1%}, rem drawdown pertama {brake}\n"
            f"  bulan: rata-rata {fmean(months):+.1%}, median {median(months):+.1%}, terburuk {months[0]:+.1%}, "
            f"terbaik {months[-1]:+.1%}, positif {sum(m > 0 for m in months) / len(months):.0%}\n"
            f"  diambil {x.taken}, dilewati: {skipped}"
        )
    return "\n".join(parts)
