"""Engine D: the rule by hand, against the research, and its place in the morning report."""

import json
from types import SimpleNamespace

import pytest
from helpers import SPREAD_BPS, btc_minutes, make_bot, make_config, ts

from sal.backtest.run import find_retests, trade_signals
from sal.backtest.simulate import simulate
from sal.broker.base import BrokerError
from sal.broker.replay import ReplayBroker
from sal.config import ConfigError
from sal.core import clock
from sal.core.bars import Bar, merge
from sal.core.retest import FIVE, RetestEngine
from sal.dashboard.server import read_state
from sal.data.minutes import Minutes
from sal.runtime import bot as bot_module
from sal.runtime.daycheck import replay_retests

QUIET = (100.0, 100.5, 99.5, 100.0)
BREAK = (100.0, 102.0, 100.0, 102.0)  # closes above 101.4, which is yesterday's high plus 0.1 ATR H1
AWAY = (102.0, 103.0, 102.0, 103.0)
TURNED = (102.0, 102.2, 101.2, 102.0)  # down to 0.2 above the level, and closed near its high
SUNK = (102.0, 102.2, 101.2, 101.4)  # the same dip, but closed near its low
BACK_INSIDE = (102.0, 102.0, 99.0, 99.5)  # 1.5 below the level, more than 0.3 ATR H1


def one_day(*later, slope=0.0, flip=False):
    """Signals of a day whose high was 101 yesterday. ATR is 1 on M15 and 4 on H1, `slope` is the H1 trend."""

    def bar(time, prices):
        o, h, low, c = (200 - p for p in prices) if flip else prices
        return Bar(time, o, max(h, low), min(h, low), c)

    engine, today = RetestEngine("BTCUSD"), clock.trading_day_start(clock.trading_day(ts(2026, 11, 3)))
    for i in range(900):
        engine.on_quarter(bar(today - (900 - i) * clock.QUARTER, QUIET))
    for i in range(300):
        middle = 100 - slope * (300 - i)
        engine.on_hour(bar(today - (300 - i) * clock.HOUR, (middle, middle + 2, middle - 2, middle)))
    yesterday = [(100.0, 101.0, 99.0, 100.0), QUIET]
    engine.on_five(bar(today - 2 * FIVE, yesterday[0]))
    engine.on_five(bar(today - FIVE, yesterday[1]))
    found = [engine.on_five(bar(today + i * FIVE, prices)) for i, prices in enumerate(later)]
    return [(i, signal) for i, signal in enumerate(found) if signal]


def test_the_rule_by_hand():
    [(when, signal)] = one_day(QUIET, BREAK, AWAY, TURNED, AWAY, TURNED)  # the second return does not count
    assert when == 3
    assert (signal.engine, signal.trigger, signal.side) == ("D", "level-retest", 1)
    assert signal.detail == {"level": 101.0}
    assert signal.distance == pytest.approx(2 * 1.5)  # twice the usual minimum of 1.5 ATR M15


def test_the_same_downwards():
    [(when, signal)] = one_day(QUIET, BREAK, AWAY, TURNED, flip=True)
    assert (when, signal.side, signal.detail) == (3, -1, {"level": 99.0})
    assert signal.distance == pytest.approx(3.0)


@pytest.mark.parametrize(
    ("later", "options"),
    [
        ((QUIET, AWAY, TURNED), {}),  # AWAY is the break here, so TURNED comes too early
        ((QUIET, BREAK, AWAY, SUNK), {}),
        ((QUIET, BREAK, BACK_INSIDE, BACK_INSIDE, TURNED), {}),  # the break had already failed
        ((QUIET, BREAK, *[AWAY] * 288, TURNED), {}),  # a day later is too late
        ((QUIET, BREAK, AWAY, TURNED), {"slope": 0.1}),  # a trend on H1
        ((QUIET, QUIET, TURNED), {}),  # nothing was broken
    ],
)
def test_no_signal(later, options):
    found = [when for when, _ in one_day(*later, **options)]
    assert found == []


def test_a_return_on_the_last_possible_bar():
    assert [when for when, _ in one_day(QUIET, BREAK, *[AWAY] * 287, TURNED)] == [289]


# --- taking the profit (spread 1, slippage 0.25, stop distance 10, so the risk is 11.25)


def minutes(*bars):
    return Minutes.from_bars(Bar(60 * i, *b) for i, b in enumerate(bars))


def test_a_buy_takes_its_profit_at_the_price_of_the_order():
    quiet = (100, 101, 99, 100)
    prices = minutes(quiet, (100, 106.875, 100, 106), quiet)  # 101.25 + half of 11.25
    out = simulate(prices, 0, 2, 1, 10, 1, target=0.5)
    assert (out.index, out.reason, out.price, out.r) == (1, "target", 106.875, 0.5)
    assert simulate(prices, 0, 2, 1, 10, 1).reason == "time"


def test_a_sell_needs_the_ask_to_reach_the_target():
    quiet = (100, 101, 99, 100)
    goal = 99.75 - 0.5 * 11.25
    assert simulate(minutes(quiet, (100, 100, goal - 0.9, 95), quiet), 0, 2, -1, 10, 1, target=0.5).reason == "time"
    out = simulate(minutes(quiet, (100, 100, goal - 1, 95), quiet), 0, 2, -1, 10, 1, target=0.5)
    assert (out.reason, out.price, out.r) == ("target", goal, 0.5)


@pytest.mark.parametrize("side", [1, -1])
def test_a_minute_that_touches_both_counts_as_a_loss(side):
    wild = minutes((100, 101, 99, 100), (100, 130, 70, 100), (100, 101, 99, 100))
    assert simulate(wild, 0, 2, side, 10, 1, target=0.5).reason == "stop"


# --- against the research, and without looking ahead


@pytest.fixture(scope="module")
def trades():
    m = btc_minutes()
    return trade_signals(find_retests("BTCUSD", list(m.quarters()), merge(m.bars(), FIVE)), m, SPREAD_BPS)


def test_same_trades_as_the_research(trades):
    pd = pytest.importorskip("pandas")
    from check_parity import compare_retests

    m = btc_minutes()
    index = pd.DatetimeIndex(pd.to_datetime(m.time, unit="s", utc=True))
    frame = pd.DataFrame({"o": m.open, "h": m.high, "l": m.low, "c": m.close}, index=index)
    expected, got, problems = compare_retests(frame, m, SPREAD_BPS, since=ts(2026, 10, 1))
    assert expected == got == len([t for t in trades if t.entry_time >= ts(2026, 10, 1)]) >= 12
    assert problems == []


@pytest.mark.parametrize("day", [22, 27, 30])
def test_no_look_ahead(day):
    m, cut = btc_minutes(), ts(2026, 10, day, 12)
    quarters, fives = list(m.quarters()), list(merge(m.bars(), FIVE))
    everything = [s for s in find_retests("BTCUSD", quarters, fives) if s.time <= cut]
    known = find_retests(
        "BTCUSD",
        [b for b in quarters if b.time + clock.QUARTER <= cut],
        [b for b in fives if b.time + FIVE <= cut],
    )
    assert known == everything
    assert known


def test_two_weeks_of_minutes_are_enough_for_the_morning(trades):
    broker = ReplayBroker({"BTCUSD": btc_minutes()}, ts(2026, 11, 1), spread_bps=SPREAD_BPS)
    first, last = (clock.trading_day(ts(2026, 10, day, 12)) for day in (12, 30))
    found = [t for day in range(first, last + 1) for t in replay_retests(broker, "BTCUSD", day, broker.now)]
    whole = [t for t in trades if first <= clock.trading_day(t.entry_time) <= last]
    assert [(t.entry_time, t.side, t.exit_time) for t in found] == [(t.entry_time, t.side, t.exit_time) for t in whole]
    assert [t.r for t in found] == pytest.approx([t.r for t in whole], abs=1e-9)
    assert len(found) >= 10


def test_too_little_history_is_said_and_not_guessed():
    broker = ReplayBroker({"BTCUSD": btc_minutes()}, ts(2026, 11, 1))
    with pytest.raises(BrokerError, match="dua minggu"):
        replay_retests(broker, "BTCUSD", clock.trading_day(ts(2026, 9, 28)), broker.now)


# --- in the bot


def morning(tmp_path, engines, minutes_of_waiting=1):
    """The bot at 06:00 in Jakarta on 21 October 2026. Engine D had two trades on the day before."""
    start = ts(2026, 10, 20, 22, 30)
    broker = ReplayBroker({"BTCUSD": btc_minutes()}, start, balance=100_000, spread_bps=SPREAD_BPS)
    bot, _, inbox = make_bot(tmp_path, start, broker, engines=engines)
    bot.step()
    bot.journal.set("report:daily", bot.journal.get("report:daily") - 1)
    for second in range(1800, 1800 + 60 * minutes_of_waiting, 5):
        broker.advance(start + second)
        bot.step()
    day = clock.trading_day(ts(2026, 10, 20, 12))
    return SimpleNamespace(bot=bot, inbox=inbox, broker=broker, paper=bot.journal.paper(day, day))


def test_the_morning_report_counts_engine_d_without_money(tmp_path):
    seen = morning(tmp_path, {"A": "shadow", "D": "shadow"})
    assert [p["exit_reason"] for p in seen.paper if p["engine"] == "D"] == ["target", "time"]
    [report] = seen.inbox.containing("<b>Laporan Selasa 20 Okt")
    assert "BTCUSD D            -    2x +0,50R" in report
    [check] = seen.bot.journal.checks(0, 1 << 40)
    assert (check["missing"], check["extra"]) == (0, 0)  # the running bot does not know engine D, and that is right
    assert seen.broker.balance == 100_000
    assert "D catat saja" in seen.inbox.texts[0]


def test_without_engine_d_nothing_changes(tmp_path):
    seen = morning(tmp_path, {"A": "shadow"})
    assert {p["engine"] for p in seen.paper} <= {"A"}
    assert "BTCUSD D" not in seen.inbox.containing("<b>Laporan")[0]


def test_trouble_with_engine_d_does_not_hold_up_the_report(tmp_path, monkeypatch):
    def broken(*_):
        raise ZeroDivisionError("salah hitung")

    monkeypatch.setattr(bot_module, "replay_retests", broken)
    seen = morning(tmp_path, {"A": "shadow", "D": "shadow"})
    assert len(seen.inbox.containing("<b>Laporan Selasa 20 Okt")) == 1
    assert len(seen.inbox.containing("catatan mesin D")) == 1
    assert len(seen.bot.journal.checks(0, 1 << 40)) == 1


def test_missing_minutes_are_asked_for_again_and_then_left_out(tmp_path, monkeypatch):
    calls = []

    def nothing(*_):
        calls.append(1)
        raise BrokerError("riwayat M1 BTCUSD belum sampai dua minggu")

    monkeypatch.setattr(bot_module, "replay_retests", nothing)
    seen = morning(tmp_path, {"A": "shadow", "D": "shadow"}, minutes_of_waiting=bot_module.REPORT_TRIES)
    assert len(calls) == bot_module.REPORT_TRIES
    assert len(seen.inbox.containing("<b>Laporan Selasa 20 Okt")) == 1
    assert len(seen.bot.journal.checks(0, 1 << 40)) == 1  # the comparison of the other engines is complete
    assert not seen.inbox.containing("tanpa hitung ulang")


def test_engine_d_can_not_be_told_to_trade(tmp_path):
    with pytest.raises(ConfigError, match="mesin D belum boleh order"):
        make_config(tmp_path, {"A": "trade", "D": "trade"})


def test_the_page_and_telegram_say_that_it_is_only_counted(tmp_path):
    seen = morning(tmp_path, {"A": "shadow", "D": "shadow"})
    state = read_state(seen.bot.config, seen.broker.now)
    [_, engine] = state["waiting"]["BTCUSD"]["engines"]
    assert engine == {"mode": "shadow", "text": "D Retest SNR: tanpa uang, hasilnya dihitung tiap pagi"}
    seen.inbox.press("/scan")
    seen.bot.step()
    assert "D Retest SNR: tanpa uang" in seen.inbox.texts[-1]
    assert json.dumps(state)
