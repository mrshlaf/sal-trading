"""Everything that goes wrong in real life: lost answers, dead connections, missing stops, strangers' positions."""

import functools
from dataclasses import replace

import pytest
from helpers import SPREAD_BPS, btc_minutes, make_bot, make_config, ts

from sal.backtest.run import find_signals
from sal.broker.base import MAGIC, REJECTED, UNKNOWN, BrokerError, Order, Result, SetupError
from sal.broker.replay import ReplayBroker, play
from sal.core import clock
from sal.core.engines import entry_problem
from sal.runtime.bot import ORDER_PATIENCE


@functools.cache
def first_signal():
    """A level break in the middle of a normal day."""
    return next(
        s
        for s in find_signals("BTCUSD", btc_minutes().quarters())
        if s.engine == "B" and s.time > ts(2026, 11, 3) and entry_problem("B", s.time) is None
    )


class Shaky(ReplayBroker):
    """A replay broker whose next answers can be spoiled."""

    def __init__(self, start, **options):
        super().__init__({"BTCUSD": btc_minutes()}, start, **{"balance": 100_000, "spread_bps": SPREAD_BPS, **options})
        self.open_answers: list = []
        self.close_answers: list = []
        self.stop_answers: list = []
        self.sent = 0
        self.real = False
        self.login = 1000001

    def open(self, order):
        self.sent += 1
        answer = self.open_answers.pop(0) if self.open_answers else None
        if answer == "lost but filled":
            super().open(order)
            return Result(UNKNOWN, detail="timeout")
        if answer == "filled without stop":
            result = super().open(order)
            self._holdings[result.ticket].position = replace(self._holdings[result.ticket].position, stop=0.0)
            return result
        if isinstance(answer, Exception):
            raise answer
        return answer or super().open(order)

    def close(self, position):
        return self.close_answers.pop(0) if self.close_answers else super().close(position)

    def set_stop(self, position, stop):
        return self.stop_answers.pop(0) if self.stop_answers else super().set_stop(position, stop)

    def account(self):
        return replace(super().account(), demo=not self.real, login=self.login)


@pytest.fixture
def scene(tmp_path):
    """Bot and broker one minute before a signal of engine B, with only that engine switched on."""

    def build(answers=(), **options):
        signal = first_signal()
        broker = Shaky(signal.time - 60, **options.pop("broker", {}))
        broker.open_answers = list(answers)
        bot, _, inbox = make_bot(tmp_path, broker.now, broker, **{"engines": {"B": "trade"}, **options})
        bot.step()
        return bot, broker, inbox, signal

    return build


def go(bot, broker, moment, every=None):
    """Move to a moment, optionally with a pass of the bot every few seconds on the way."""
    while every and broker.now + every < moment:
        broker.advance(broker.now + every)
        bot.step()
    broker.advance(moment)
    bot.step()


def only_trade(bot):
    trades = bot.journal.active() + bot.journal.closed()
    assert len(trades) == 1
    return trades[0]


def test_normal_entry(scene):
    bot, broker, inbox, signal = scene()
    go(bot, broker, signal.time + 2)
    trade = only_trade(bot)
    assert (trade.status, trade.side, trade.tag) == ("open", signal.side, f"sal-B-BTCUSD-{signal.time // 60:x}")
    assert len(trade.tag) <= 31
    assert len(inbox.containing("OPEN POSITION")) == 1


def test_lost_answer_but_filled(scene):
    bot, broker, inbox, signal = scene(["lost but filled"])
    go(bot, broker, signal.time + 2)
    go(bot, broker, signal.time + 300, every=5)
    assert only_trade(bot).status == "open"
    assert broker.sent == 1
    assert len(broker.positions()) == 1
    assert len(inbox.containing("OPEN POSITION")) == 1


def test_lost_answer_and_never_filled(scene):
    bot, broker, inbox, signal = scene([Result(UNKNOWN, detail="timeout")])
    go(bot, broker, signal.time + 2)
    assert only_trade(bot).status == "planned"
    go(bot, broker, signal.time + ORDER_PATIENCE + 10, every=5)
    assert broker.sent == 1  # an order with an unknown fate is never repeated
    assert bot.journal.active() == []
    assert inbox.containing("tidak pernah sampai")
    assert bot.journal.signals(0, 1 << 40)[-1]["reason"] == "rejected"


def test_order_that_shows_up_after_we_gave_up(scene):
    bot, broker, _, signal = scene([Result(UNKNOWN, detail="timeout")])
    go(bot, broker, signal.time + 2)
    go(bot, broker, signal.time + ORDER_PATIENCE + 10, every=5)
    broker.open(
        Order("BTCUSD", signal.side, 0.5, broker.quote("BTCUSD").bid - signal.side * 900, MAGIC["B"], tag_of(bot))
    )
    go(bot, broker, broker.now + 5)
    go(bot, broker, broker.now + 5)
    assert only_trade(bot).status == "open"


def tag_of(bot):
    return bot.journal._trades("1=1")[0].tag


def test_rejected_order(scene):
    bot, broker, inbox, signal = scene([Result(REJECTED, detail="No money (10019)")])
    go(bot, broker, signal.time + 2)
    go(bot, broker, signal.time + 60, every=5)
    assert broker.sent == 1
    assert bot.journal.signals(0, 1 << 40)[-1]["reason"] == "rejected"
    assert len(inbox.containing("No money")) == 1


def test_order_that_could_not_be_sent_is_tried_again(scene):
    bot, broker, _, signal = scene([BrokerError("terminal sibuk")])
    go(bot, broker, signal.time + 2)
    assert bot.journal.active() == []
    go(bot, broker, signal.time + 4)
    assert only_trade(bot).status == "open"


def test_crash_between_plan_and_order(scene, tmp_path):
    """The journal knows a plan, the broker knows nothing. After the restart it must not be sent."""
    bot, broker, _, signal = scene()
    signal_id = bot.journal.add_signal(signal, signal.time)
    bot.journal.plan(
        **{
            "signal_id": signal_id,
            "tag": "sal-B-BTCUSD-x",
            "symbol": "BTCUSD",
            "engine": "B",
            "trigger": "level-break",
        },
        **{"side": 1, "lots": 0.1, "created_at": signal.time, "flat_at": clock.next_flat(signal.time)},
        **{"wanted_price": 1.0, "stop": 0.5, "distance": 0.5, "spread": 0.0, "risk": 1.0},
    )
    go(bot, broker, signal.time + ORDER_PATIENCE + 10, every=5)
    assert broker.sent == 0
    assert bot.journal.active() == []


def test_disconnected_for_twenty_minutes(scene):
    bot, broker, inbox, signal = scene()
    broker.online = False
    go(bot, broker, signal.time + 1200, every=20)
    assert not bot.online
    assert len(inbox.containing("Broker tidak tersambung")) == 1
    broker.online = True
    go(bot, broker, signal.time + 1300, every=20)
    assert bot.online
    assert len(inbox.containing("Tersambung lagi")) == 1
    missed = bot.journal.signals(signal.time - 1, signal.time)
    assert [(s["decision"], s["reason"]) for s in missed] == [("missed", "late")]
    (text,) = inbox.containing("Sinyal tidak jadi entry")  # two signals came while it was away, that is one message
    assert text.count("bot sedang mati atau putus") == 2
    assert broker.sent == 0


def test_late_close_after_downtime(scene):
    bot, broker, inbox, signal = scene()
    go(bot, broker, signal.time + 2)
    trade = only_trade(bot)
    broker._holdings[trade.ticket].position = replace(
        broker._holdings[trade.ticket].position, stop=trade.stop - trade.side * 1e5
    )
    go(bot, broker, trade.flat_at + 3600)  # the bot slept through the close
    go(bot, broker, trade.flat_at + 3602)
    trade = only_trade(bot)
    assert (trade.status, trade.exit_reason) == ("closed", "time")
    assert len(inbox.containing("Tutup karena jam tutup")) == 1


def test_missing_stop_is_restored(scene):
    bot, broker, inbox, signal = scene(["filled without stop"])
    go(bot, broker, signal.time + 2)
    assert broker.positions()[0].stop == only_trade(bot).stop
    assert inbox.containing("sudah dipasang lagi")


def test_position_without_a_possible_stop_is_closed(scene):
    bot, broker, inbox, signal = scene(["filled without stop"])
    broker.stop_answers = [Result(REJECTED, detail="invalid stops")] * 9
    go(bot, broker, signal.time + 2)
    go(bot, broker, signal.time + 30, every=2)
    trade = only_trade(bot)
    assert (trade.status, trade.exit_reason) == ("closed", "no-stop")
    assert inbox.containing("posisi ditutup")


def test_close_is_repeated_until_it_works(scene):
    bot, broker, inbox, signal = scene()
    go(bot, broker, signal.time + 2)
    trade = only_trade(bot)
    broker._holdings[trade.ticket].position = replace(
        broker._holdings[trade.ticket].position, stop=trade.stop - trade.side * 1e5
    )
    broker.close_answers = [Result(REJECTED, detail="Market closed (10018)")] * 4
    go(bot, broker, trade.flat_at + 1)
    go(bot, broker, trade.flat_at + 120, every=2)
    assert only_trade(bot).status == "closed"
    assert len(inbox.containing("belum bisa ditutup")) == 1


def test_orphan_with_our_mark_is_adopted(scene):
    bot, broker, inbox, _ = scene()
    bid = broker.quote("BTCUSD").bid
    broker.open(Order("BTCUSD", 1, 0.1, round(bid - 500, 2), MAGIC["C"], "sal-C-BTCUSD-lama"))
    go(bot, broker, broker.now + 2)
    go(bot, broker, broker.now + 2)
    trade = only_trade(bot)
    assert (trade.status, trade.engine, trade.trigger) == ("open", "C", "adopted")
    assert inbox.containing("tidak ada di jurnal")
    broker._holdings[trade.ticket].position = replace(broker._holdings[trade.ticket].position, stop=1.0)
    go(bot, broker, trade.flat_at + 1)
    go(bot, broker, trade.flat_at + 5)
    assert only_trade(bot).status == "closed"


def test_second_bot_with_an_empty_journal_does_not_double_the_order(scene, tmp_path):
    bot, broker, _, signal = scene()
    second, _, _ = make_bot(tmp_path / "second", broker.now, broker, engines={"B": "trade"})
    second.step()
    go(bot, broker, signal.time + 2)
    second._synced = True
    second._signals(broker.now)
    assert broker.sent == 1
    assert second.journal.signals(0, 1 << 40)[-1]["reason"] == "duplicate"


def test_wide_spread(scene):
    bot, broker, inbox, signal = scene(broker={"spread_bps": 30})
    go(bot, broker, signal.time + 2)
    assert broker.sent == 0
    assert bot.journal.signals(0, 1 << 40)[-1]["reason"] == "spread"
    (text,) = inbox.containing("Sinyal tidak jadi entry")
    assert "BTCUSD B" in text and "spread terlalu lebar" in text


def test_a_signal_the_rules_skip_too_is_not_worth_a_message(scene, monkeypatch):
    bot, broker, inbox, signal = scene()
    monkeypatch.setattr("sal.runtime.bot.entry_problem", lambda engine, now: "near-close")
    go(bot, broker, signal.time + 2)
    assert broker.sent == 0
    assert bot.journal.signals(0, 1 << 40)[-1]["reason"] == "near-close"
    assert not inbox.containing("tidak jadi entry")


# --- account


def test_algo_trading_switched_off(scene, monkeypatch):
    bot, broker, inbox, signal = scene()
    account = broker.account
    monkeypatch.setattr(broker, "account", lambda: replace(account(), can_trade=False))
    go(bot, broker, signal.time + 2)
    assert broker.sent == 0
    assert bot.journal.signals(0, 1 << 40)[-1]["reason"] == "algo-off"
    assert len(inbox.containing("Algo Trading di terminal MT5 mati")) == 1


def test_drawdown_brake_and_release(scene):
    bot, broker, inbox, signal = scene(max_drawdown_pct=10)
    go(bot, broker, signal.time - 30)
    broker.balance *= 0.89  # a loss, not a withdrawal
    go(bot, broker, signal.time + 2)
    assert broker.sent == 0
    assert bot.journal.signals(0, 1 << 40)[-1]["reason"] == "drawdown"
    go(bot, broker, broker.now + 10, every=2)  # a sudden jump is looked at a few times before it counts
    assert len(inbox.containing("Rem drawdown aktif")) == 1
    inbox.press("lanjut")
    bot.step()
    assert bot.journal.get("halted")  # needs a second, deliberate press
    inbox.press(inbox.buttons[-1][0][0][1])
    bot.step()
    assert not bot.journal.get("halted")
    assert bot.account_state().drawdown == 0


def test_deposit_and_withdrawal_do_not_trigger_the_brake(scene):
    bot, broker, inbox, _ = scene(max_drawdown_pct=10, engines={"B": "shadow"})
    broker.deposit(50_000)
    go(bot, broker, broker.now + 61, every=16)
    broker.deposit(-90_000)
    go(bot, broker, broker.now + 61, every=16)
    assert len(inbox.containing("Tercatat setoran")) == len(inbox.containing("Tercatat penarikan")) == 1
    assert bot.account_state().drawdown == pytest.approx(0, abs=1e-9)
    assert not bot.journal.get("halted")


def test_daily_loss_limit(scene):
    bot, broker, inbox, signal = scene(daily_loss_pct=2)
    broker.balance *= 0.97
    go(bot, broker, signal.time + 2)
    assert bot.journal.signals(0, 1 << 40)[-1]["reason"] == "daily-loss"
    assert len(inbox.containing("sudah melewati batas")) == 1


def live_config(folder, armed):
    return replace(make_config(folder, {"B": "trade"}), account="live", armed=armed)


@pytest.mark.parametrize(
    ("armed", "confirm", "sent"), [(False, "1000001", 0), (True, None, 0), (True, "999", 0), (True, "1000001", 1)]
)
def test_real_money_needs_two_keys(tmp_path, armed, confirm, sent):
    signal = first_signal()
    broker = Shaky(signal.time - 60)
    broker.real = True
    bot, _, inbox = make_bot(tmp_path, broker.now, broker, config=live_config(tmp_path, armed))
    bot.live_confirm = confirm
    bot.step()
    go(bot, broker, signal.time + 2)
    assert broker.sent == sent
    assert bool(inbox.containing("Uang asli belum diizinkan")) == (sent == 0)


def test_on_a_shared_account_only_our_own_loss_locks_the_day(tmp_path):
    signal = first_signal()
    broker = Shaky(signal.time - 60)
    config = replace(make_config(tmp_path, {"B": "trade"}, daily_loss_pct=2), shared_account=True)
    bot, _, inbox = make_bot(tmp_path, broker.now, broker, config=config)
    bot.step()
    broker.balance *= 0.95  # the other bot had a bad morning
    go(bot, broker, signal.time + 20, every=2)
    assert broker.sent == 1
    assert not inbox.containing("Rugi hari ini")
    trade = only_trade(bot)
    holding = broker._holdings[trade.ticket]
    holding.position = replace(holding.position, lots=holding.position.lots * 40)  # now we lose, and a lot
    broker._finish(trade.ticket, broker.now, trade.stop, "stop")
    go(bot, broker, broker.now + 60, every=2)
    assert len(inbox.containing("Rugi hari ini")) == 1
    assert bot.account_state().day_change < -0.02
    bot.reset_brakes()
    assert bot.account_state().day_change == pytest.approx(0)


def test_account_switched_under_the_bot(scene):
    bot, broker, inbox, signal = scene()
    broker.login = 555
    go(bot, broker, signal.time + 2)
    go(bot, broker, signal.time + 90, every=5)
    assert broker.sent == 0
    assert inbox.containing("Jurnal ini milik akun")


def test_wrong_account_at_the_start_stops_the_bot(tmp_path):
    class Wrong(Shaky):
        def connect(self):
            raise SetupError("akun salah")

    bot, _, _ = make_bot(tmp_path, first_signal().time, Wrong(first_signal().time))
    with pytest.raises(SetupError):
        bot.step()


def test_error_in_one_part_does_not_stop_the_others(scene, monkeypatch):
    bot, broker, inbox, signal = scene()
    monkeypatch.setattr(bot, "_signals", lambda now: 1 / 0)
    go(bot, broker, signal.time + 2)
    go(bot, broker, signal.time + 60, every=5)
    assert len(inbox.containing("ZeroDivisionError")) == 1  # told once, not every pass
    inbox.press("status")
    bot.step()
    assert inbox.containing("STATUS AKUN")


def test_revised_bar_rebuilds_the_indicators(scene):
    bot, broker, _, signal = scene()
    bars = broker._quarters["BTCUSD"]
    index = next(i for i, b in enumerate(bars) if b.time + 900 == signal.time - 900)
    old = bars[index]
    bars[index] = old._replace(close=old.close + 1)
    try:
        before = bot.streams["BTCUSD"]
        go(bot, broker, signal.time + 2)
        assert bot.streams["BTCUSD"] is not before
        assert bot.streams["BTCUSD"].last_bar.time == signal.time - 900
    finally:
        bars[index] = old


def test_closing_from_outside_is_noticed(scene):
    bot, broker, inbox, signal = scene()
    go(bot, broker, signal.time + 2)
    trade = only_trade(bot)
    broker._finish(trade.ticket, broker.now, trade.entry_price, "manual")
    go(bot, broker, signal.time + 10)
    assert only_trade(bot).exit_reason == "manual"
    assert inbox.containing("ditutup dari luar bot")


def test_deposit_that_reaches_the_balance_before_the_history(scene):
    bot, broker, _, _ = scene(max_drawdown_pct=10, engines={"B": "shadow"})
    broker.balance += 50_000  # the terminal already shows the money, the deal is not there yet
    go(bot, broker, broker.now + 16)
    broker.balance -= 50_000
    broker.deposit(50_000)
    go(bot, broker, broker.now + 60, every=2)
    assert bot.account_state().drawdown == pytest.approx(0, abs=1e-9)
    assert bot.account_state().day_change == pytest.approx(0, abs=1e-9)


def test_whole_week_with_random_trouble(tmp_path):
    """Lost answers and refused orders all week: never two positions for one signal, never a forgotten one."""
    start = ts(2026, 11, 3)
    broker = Shaky(start)
    broker.open_answers = [
        "lost but filled",
        Result(REJECTED, detail="x"),
        Result(UNKNOWN),
        None,
        "filled without stop",
    ] * 4
    broker.close_answers = [Result(REJECTED, detail="busy")] * 3
    bot, _, _ = make_bot(tmp_path, start, broker)

    def step():
        for _ in range(12):  # several passes per moment, as in real life
            bot.step()
            broker.now += 10
        broker.now -= 120

    play(step, broker, start, ts(2026, 11, 6, 23))
    assert bot.journal.active() == []
    assert broker.positions() == []
    closed = bot.journal.closed()
    assert len({t.signal_id for t in closed}) == len(closed)
    assert broker.balance - 100_000 == pytest.approx(sum(t.profit for t in closed))
