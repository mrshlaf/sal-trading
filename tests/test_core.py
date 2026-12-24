"""Bars, indicators, levels, sizing and account protection, checked by hand-made numbers."""

import pytest

from sal.core.bars import Bar, is_valid, merge
from sal.core.indicators import Atr, Ema
from sal.core.levels import SWING_LIFE, LevelBook
from sal.core.risk import AccountState, Limits, Performance, entry_block
from sal.core.sizing import position_size

# --- bars and indicators


def test_merge_aligns_to_the_clock_and_keeps_extremes():
    minutes = [Bar(840 + 60 * i, 10 + i, 11 + i, 9 + i, 10.5 + i) for i in range(4)]  # 14, 15, 16, 17 minutes past
    assert list(merge(minutes, 900)) == [Bar(0, 10, 11, 9, 10.5), Bar(900, 11, 14, 10, 13.5)]


def test_is_valid():
    assert is_valid(Bar(0, 10, 11, 9, 10))
    assert not is_valid(Bar(0, 10, 10.5, 9, 11))
    assert not is_valid(Bar(0, 10, 11, 0, 10))


def test_ema():
    ema = Ema(3)  # weight 0.5
    assert [ema.update(x) for x in (10, 12, 11)] == [10, 11, 11]


def test_atr_averages_first_and_smooths_later():
    atr = Atr(2)
    assert atr.update(Bar(0, 10, 12, 9, 11)) == 3
    assert atr.update(Bar(1, 11, 12, 11, 12)) == 2  # average of 3 and 1
    assert atr.update(Bar(2, 15, 16, 15, 16)) == 3  # gap counts: 16 - 12 = 4, then (2 + 4) / 2


# --- levels


def hours_with_peak(peak=110.0):
    highs = [101, 102, 103, 104, 105, peak, 105, 104, 103, 102, 101]
    return [Bar(i * 3600, h - 1, h, h - 2, h - 1) for i, h in enumerate(highs)]


def book_with_resistance(peak=110.0):
    book = LevelBook()
    for bar in hours_with_peak(peak):
        book.on_hour(bar, bar.time + 3600)
    quiet = Bar(39600, 101, 102, 100, 101)
    assert book.on_bar(quiet, 40500, 0, 101, 1.0, 2.0) is None  # the swing is known now and usable from the next bar
    assert book.on_bar(quiet._replace(time=40500), 41400, 0, 101, 1.0, 2.0) is None
    return book


def step(book, close, previous, time=41400, day=0):
    bar = Bar(time, previous, max(close, previous), min(close, previous), close)
    return book.on_bar(bar, time + 900, day, previous, 1.0, 2.0)


def test_swing_high_becomes_resistance():
    assert (110.0, 1) in book_with_resistance().active()


def test_break_needs_a_close_beyond_the_buffer():
    assert step(book_with_resistance(), 110.19, 109) is None  # buffer is 0.10 x 2.0 = 0.2
    found = step(book_with_resistance(), 110.3, 109)
    assert (found.side, found.level) == (1, 110.0)
    assert found.distance == pytest.approx(1.5)  # at least 1.5 ATR M15


def test_break_that_ran_too_far_is_skipped_and_the_level_is_gone():
    book = book_with_resistance()
    assert step(book, 116, 109) is None  # stop would need 6 + 0.5, the limit is 3 x 2.0
    assert (110.0, 1) not in book.active()


def test_level_expires():
    book = book_with_resistance()
    assert step(book, 111, 109, time=11 * 3600 + SWING_LIFE) is None


def test_yesterdays_high_and_low_are_levels_today():
    book = LevelBook()
    book.on_bar(Bar(0, 100, 105, 95, 100), 900, 7, None, 1.0, 2.0)
    book.on_bar(Bar(900, 100, 101, 99, 100), 1800, 8, 100, 1.0, 2.0)
    assert sorted(book.active()) == [(95, -1), (105, 1)]
    found = book.on_bar(Bar(1800, 96, 96, 94, 94.5), 2700, 8, 96, 1.0, 2.0)
    assert (found.side, found.level) == (-1, 95)


# --- sizing


def test_size_rounds_down():
    size = position_size(100, 3000, 0.01, 0.01, 100)
    assert size.lots == 0.03
    assert size.risk == pytest.approx(90)


def test_smallest_lot_up_to_one_and_a_half_times_the_budget():
    assert position_size(4, 600, 0.01, 0.01, 100) == (0.01, 6.0, None)
    too_big = position_size(4, 601, 0.01, 0.01, 100)
    assert (too_big.lots, too_big.problem) == (0.0, "min-lot")


def test_size_is_capped_and_never_negative():
    assert position_size(1e9, 1, 0.01, 0.01, 50).lots == 50
    assert position_size(0, 10, 0.01, 0.01, 50).problem == "no-budget"
    assert position_size(10, 0, 0.01, 0.01, 50).problem == "no-budget"


# --- account protection

FINE = AccountState(equity=1000, day_change=0, drawdown=0, open_risk=0, open_positions=0)
LIMITS = Limits()


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({}, None),
        ({"paused": True}, "paused"),
        ({"halted": True}, "drawdown"),
        ({"drawdown": 0.15}, "drawdown"),
        ({"day_change": -0.015}, "daily-loss"),
        ({"open_positions": 4}, "max-positions"),
        ({"open_risk": 12.0}, "open-risk"),
        ({"equity": 0.0}, "no-budget"),
    ],
)
def test_entry_block(change, reason):
    state = AccountState(**{**{name: getattr(FINE, name) for name in FINE.__slots__}, **change})
    assert entry_block(state, LIMITS, new_risk=3.5) == reason


def test_deposits_do_not_look_like_profit():
    p = Performance.start(1000, day=1)
    p.update(1100, 1)  # +10%
    p.update(2100, 1, flow=1000)
    assert p.day_change(2100) == pytest.approx(0.10)
    assert p.drawdown(2100) == pytest.approx(0)
    p.update(1050, 1, flow=-1050)  # taking half out is not a loss
    assert p.drawdown(1050) == pytest.approx(0)
    assert p.drawdown(945) == pytest.approx(0.10)


def test_new_day_and_forgiveness():
    p = Performance.start(1000, day=1)
    p.update(900, 2)
    assert p.day_change(900) == 0
    assert p.day_change(891) == pytest.approx(-0.01)
    assert p.drawdown(900) == pytest.approx(0.10)
    p.forgive(900)
    assert p.drawdown(900) == 0
