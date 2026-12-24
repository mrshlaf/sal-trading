"""The simulator by hand, and the engines against an independent implementation."""

import csv
import gzip
import io
from pathlib import Path

import pytest
from check_parity import compare
from helpers import SPREAD_BPS, btc_minutes, ts

from sal.backtest.account import run_account
from sal.backtest.report import day_t_value, full_report
from sal.backtest.run import backtest, find_signals
from sal.backtest.simulate import simulate
from sal.core.bars import Bar
from sal.core.engines import HISTORY_BARS, WARMUP_BARS, entry_problem
from sal.core.risk import Limits
from sal.data.minutes import Minutes

GOLDEN = Path(__file__).parent.parent / "research" / "golden" / "BTC.csv.gz"


def minutes(*bars):
    return Minutes.from_bars(Bar(60 * i, *b) for i, b in enumerate(bars))


# --- one position (spread 1, so slippage is 0.25; stop distance 10, so the risk is 11.25)


def test_buy_until_the_close_pays_spread_and_slippage_twice():
    out = simulate(minutes((100, 101, 99, 100), (105, 106, 104, 105), (120, 121, 119, 120)), 0, 2, 1, 10, 1)
    assert (out.fill, out.stop, out.reason, out.price) == (101.25, 90, "time", 119.75)
    assert out.r == pytest.approx((119.75 - 101.25) / 11.25)


def test_buy_stopped():
    out = simulate(minutes((100, 101, 99, 100), (95, 96, 89, 95), (120, 121, 119, 120)), 0, 2, 1, 10, 1)
    assert (out.index, out.reason, out.price) == (1, "stop", 89.75)
    assert out.r == pytest.approx(-11.5 / 11.25)


def test_gap_through_the_stop_costs_more():
    out = simulate(minutes((100, 101, 99, 100), (80, 81, 79, 80), (120, 121, 119, 120)), 0, 2, 1, 10, 1)
    assert out.price == 79.75


def test_sell_is_stopped_by_the_ask():
    quiet = (100, 109.9, 99, 100)
    assert simulate(minutes(quiet, (100, 109.9, 99, 100), quiet), 0, 2, -1, 10, 1).reason == "time"
    out = simulate(minutes(quiet, (100, 110, 99, 100), quiet), 0, 2, -1, 10, 1)  # bid 110 is ask 111
    assert (out.fill, out.stop, out.reason, out.price) == (99.75, 111, "stop", 111.25)


def test_minutes_reject_disorder():
    with pytest.raises(ValueError, match="time order"):
        Minutes.from_bars([Bar(60, 1, 1, 1, 1), Bar(0, 1, 1, 1, 1)])


# --- the engines


@pytest.fixture(scope="module")
def trades():
    return backtest("BTCUSD", btc_minutes(), SPREAD_BPS)


def test_same_trades_as_the_nine_year_reference(trades):
    """The file holds trades of an independent program that started in 2018; ours starts in September."""
    expected, got, problems = compare(GOLDEN, trades, since=ts(2026, 11, 1))
    assert expected == got == 90
    assert problems == []


def test_same_trades_as_the_reference_on_the_same_data(trades, tmp_path):
    pd = pytest.importorskip("pandas")
    from reference_engine import run

    m = btc_minutes()
    index = pd.DatetimeIndex(pd.to_datetime(m.time, unit="s", utc=True))
    frame = pd.DataFrame({"o": m.open, "h": m.high, "l": m.low, "c": m.close}, index=index)
    text = io.StringIO()
    run(frame, "BTC", SPREAD_BPS).to_csv(text, index=False)
    path = tmp_path / "reference.csv.gz"
    with gzip.open(path, "wt") as file:
        file.write(text.getvalue())
    expected, got, problems = compare(path, trades)
    assert expected == got > 150
    assert problems == []


@pytest.fixture(scope="module")
def quarters():
    return list(btc_minutes().quarters())


@pytest.mark.parametrize("cut", [2000, 3777, 5555])
def test_no_look_ahead(quarters, cut):
    """What is known at a moment must not change when the future is added."""
    known = find_signals("BTCUSD", quarters[:cut])
    later = [s for s in find_signals("BTCUSD", quarters) if s.time <= quarters[cut - 1].time + 900]
    assert known == later
    assert known


def test_a_live_start_with_two_months_of_history_gives_the_same_signals(quarters):
    since = quarters[-900].time
    full = [s for s in find_signals("BTCUSD", quarters) if s.time > since]
    short = [s for s in find_signals("BTCUSD", quarters[-HISTORY_BARS:]) if s.time > since]
    assert [(s.time, s.engine, s.trigger, s.side) for s in full] == [
        (s.time, s.engine, s.trigger, s.side) for s in short
    ]
    assert max(abs(a.distance - b.distance) for a, b in zip(full, short, strict=True)) < 1e-6


def test_nothing_before_the_warm_up(quarters):
    assert find_signals("BTCUSD", quarters[: WARMUP_BARS - 1]) == []


@pytest.mark.parametrize(
    ("engine", "moment", "problem"),
    [
        ("B", ts(2026, 11, 3, 15, 0), None),
        ("B", ts(2026, 11, 3, 20, 0), "between-sessions"),  # 15:00 New York
        ("B", ts(2026, 11, 3, 23, 29), "between-sessions"),
        ("B", ts(2026, 11, 3, 23, 30), None),  # 18:30 New York
        ("C", ts(2026, 11, 7, 12, 0), "weekend"),
        ("B", ts(2026, 11, 8, 23, 30), None),  # Sunday evening in New York is Monday's session
        ("A", ts(2026, 11, 3, 20, 29), None),
        ("A", ts(2026, 11, 3, 20, 30), "near-close"),
    ],
)
def test_entry_hours(engine, moment, problem):
    assert entry_problem(engine, moment) == problem


# --- money


def test_account_follows_the_trades(trades):
    x = run_account(trades, 1_000_000, Limits(max_open_risk=0.05, max_positions=20, daily_loss=0.05))
    assert x.taken == len(trades)
    assert x.skipped == {}
    assert x.growth == pytest.approx(sum(t.r for t in trades) * 0.0035, abs=0.03)  # compounding explains the rest


def test_small_account_skips_what_it_cannot_afford(trades):
    x = run_account(trades, 300, Limits())
    assert x.skipped["min-lot"] > x.taken


def test_report_mentions_every_engine(trades):
    text = full_report(trades, "AB", 1500, Limits())
    assert "A Sesi New York" in text
    assert "Gabungan A+B" in text
    assert day_t_value(trades) != 0


def test_reading_csv(tmp_path):
    path = tmp_path / "x.csv"
    with open(path, "w", newline="") as file:
        csv.writer(file).writerows([["time", "open", "high", "low", "close"], [60, 2, 3, 1, 2], [0, 1, 2, 0.5, 1]])
    assert list(Minutes.read(path).time) == [0, 60]
