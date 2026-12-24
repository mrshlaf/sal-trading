"""The second opinion: it may only say yes or no, it never holds up the loop, and it stays within its budget."""

import json
import time
import urllib.error
from dataclasses import replace

import pytest
from helpers import btc_minutes, make_bot, make_config, ts
from test_failures import Shaky, first_signal, go

from sal import cli, reports
from sal.broker.base import MAGIC, REJECTED, UNKNOWN, BrokerError, Order, Result
from sal.broker.replay import play
from sal.check import Report, check
from sal.config import Ai, ConfigError, load_config, parse_config
from sal.core import clock
from sal.core.engines import SignalStream
from sal.runtime.advisor import MIN_BARS, RESERVE, TRIES, Advisor, Verdict, facts, price_of, read_reply

KEY = "kunci-rahasia-1234567890"
YES = Verdict(True, "tren <searah>", 80, 1.0, 1.5)
NO = Verdict(False, "break balik", 70, 1.0, 1.5)
SILENT = Verdict(None, "TimeoutError", 0, 15.0, 36.0)


class Oracle:
    """An advisor whose answers are fixed, given a number of looks after the question."""

    def __init__(self, verdict, looks=0):
        self.verdict, self.looks = verdict, looks
        self.questions = {}
        self._left = {}

    def ask(self, signal_id, data):
        assert signal_id not in self.questions, "asked twice"
        self.questions[signal_id], self._left[signal_id] = data, self.looks

    def answer(self, signal_id):
        self._left[signal_id] -= 1
        return self.verdict if self._left[signal_id] < 0 else None


def play_signal(tmp_path, oracle, seconds=300, **ai):
    signal = first_signal()
    config = replace(make_config(tmp_path, {"B": "trade"}), ai=Ai(enabled=True, **ai))
    bot, broker, inbox = make_bot(tmp_path, signal.time - 60, config=config)
    bot.advisor = oracle
    for now in range(signal.time - 60, signal.time + seconds):
        broker.advance(now)
        bot.step()
    [recorded] = [s for s in bot.journal.signals(0, 1 << 40) if s["time"] == signal.time]
    return bot, inbox, recorded


def test_yes_opens_the_position_and_shows_the_reason(tmp_path):
    oracle = Oracle(YES, looks=3)
    bot, inbox, signal = play_signal(tmp_path, oracle)
    [trade] = bot.journal.active()
    assert signal["decision"] == "entered"
    assert trade.created_at - signal["time"] <= 10
    assert "✅ setuju <code>80%</code> tren &lt;searah&gt;" in inbox.containing("OPEN POSITION")[0]
    assert len(oracle.questions) == 1
    assert bot.ai_spent(signal["time"]) == 1.0  # the reserve was given back


def test_no_skips_the_signal_and_tells_why(tmp_path):
    bot, inbox, signal = play_signal(tmp_path, Oracle(NO))
    assert (signal["decision"], signal["reason"]) == ("skipped", "ai-no")
    assert not bot.journal.created(0, 1 << 40)
    assert len(inbox.containing("AI MENOLAK SINYAL")) == 1
    assert bot.journal.verdict(signal["id"])["reason"] == "break balik"


@pytest.mark.parametrize(("rule", "decision"), [("skip", "skipped"), ("trade", "entered")])
def test_no_answer_follows_the_setting(tmp_path, rule, decision):
    bot, inbox, signal = play_signal(tmp_path, Oracle(SILENT), without_answer=rule)
    assert signal["decision"] == decision
    assert signal["reason"] == ("ai-off" if rule == "skip" else "")
    assert len(inbox.containing("AI TIDAK MENJAWAB")) == 1
    assert bot.ai_spent(signal["time"]) == 15.0


def test_an_answer_that_never_comes_costs_only_this_signal(tmp_path):
    bot, _, signal = play_signal(tmp_path, Oracle(YES, looks=10**6))
    assert (signal["decision"], signal["reason"]) == ("skipped", "ai-off")
    assert bot.ai_spent(signal["time"]) == TRIES * RESERVE  # maybe it was billed, so it counts
    assert not bot._asked


def test_the_daily_limit_is_never_crossed(tmp_path):
    signal = first_signal()
    config = replace(make_config(tmp_path, {"B": "trade"}), ai=Ai(enabled=True, daily_limit_idr=200))
    bot, broker, inbox = make_bot(tmp_path, signal.time - 60, config=config)
    bot.advisor = oracle = Oracle(YES)
    bot.journal.set("ai_spent", [signal.time // clock.DAY, 200 - TRIES * RESERVE + 1])
    for now in range(signal.time - 60, signal.time + 60):
        broker.advance(now)
        bot.step()
    assert not oracle.questions
    assert bot.journal.signals(0, 1 << 40)[-1]["reason"] == "ai-budget"
    assert "batas biaya harian habis" in inbox.containing("AI TIDAK MENJAWAB")[0]
    assert bot.ai_spent(signal.time + clock.DAY) == 0  # a new day starts at zero


def test_always_yes_equals_no_ai(tmp_path):
    start, end = ts(2026, 11, 2), ts(2026, 11, 5)
    results = []
    for name, advisor in (("a", None), ("b", Oracle(YES))):
        folder = tmp_path / name
        folder.mkdir()
        bot, broker, _ = make_bot(folder, start)
        bot.advisor = advisor
        play(bot.step, broker, start, end)
        results.append([(t.tag, t.lots, t.stop, t.entry_price, t.r) for t in bot.journal.closed()])
    assert results[0] and results[0] == results[1]


def test_reports_say_whether_the_ai_helps(tmp_path):
    bot, inbox, signal = play_signal(tmp_path, Oracle(NO))
    s, day = first_signal(), clock.trading_day(signal["time"])
    with bot.journal._db as db:
        db.execute(
            "INSERT INTO paper VALUES(?,?,?,?,?,?,?,1,1,?,1,'stop',-1.0,-1.1)",
            (day, s.symbol, s.engine, s.trigger, s.side, s.time, s.time, s.time + 60),
        )
    text = bot.cards.report(reports.summarize(bot.journal, day, day), "x")
    assert "AI setuju 0, tolak 1 (-1,00R), biaya Rp1" in text
    assert "ditolak AI 1" in text
    assert "ai.csv" in [path.name for path in reports.export_csv(bot.journal, tmp_path / "csv")]
    inbox.press("/status")
    bot.step()
    assert "hari ini Rp1 dari Rp200" in inbox.texts[-1]


# --- what is sent


def view_of(side):
    """A made-up market in which everything supports `side`."""
    stream = SignalStream("BTCUSD")
    bars = list(btc_minutes().quarters())[:1200]
    for bar in bars:
        stream.on_bar(bar)
    last = bars[-1]
    top = last.open + 100
    bars[-1] = (
        last._replace(high=top, low=last.open, close=top)
        if side > 0
        else last._replace(high=last.open, low=last.open - 100, close=last.open - 100)
    )
    return bars, stream.outlook(last.time + 900)


@pytest.mark.parametrize("side", [1, -1])
def test_buy_and_sell_are_described_alike(side):
    """The model once read a strong SELL bar as a bar that closed at the top."""
    bars, view = view_of(side)
    signal = replace(first_signal(), side=side, trend=side)
    data = facts(signal, bars[-MIN_BARS:], view, 10.0, signal.time)
    assert data["last_bar"]["closed"] == "near the best end"
    assert data["last_bar"]["body_in_atr"] > 0
    assert data["h1_trend_ema50_200"] == "with trade"


def test_no_private_data_leaves(tmp_path):
    oracle = Oracle(YES)
    bot, _, _ = play_signal(tmp_path, oracle)
    [sent] = oracle.questions.values()
    text = json.dumps(sent).lower()
    assert str(bot.account.login) not in text
    assert not any(word in text for word in ("equity", "balance", "login", "lot", "risk"))


# --- the wire


def reply(content, **usage):
    return {"choices": [{"message": {"content": content}}], "usage": usage}


GOOD = reply('{"approve":true,"confidence":78,"reason":"oke"}', cost_idr=1, cost_milli_idr=700)


def advisor_with(*answers):
    left, sent = list(answers), []

    def post(url, payload, headers, timeout):
        sent.append((url, payload, headers, timeout))
        answer = left.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    return Advisor(Ai(), KEY, post=post), sent


def test_a_hanging_server_is_asked_again():
    advisor, sent = advisor_with(TimeoutError("slow"), GOOD)
    verdict = advisor.judge({})
    assert (verdict.approve, verdict.confidence, verdict.reason) == (True, 78, "oke")
    assert verdict.cost == RESERVE + 1
    assert len(sent) == 2


@pytest.mark.parametrize(
    "bad",
    [
        reply(""),
        reply("maaf"),
        reply(None),
        reply('{"approve":"yes","confidence":78}'),
        reply('{"approve":true,"confidence":780}'),
        reply('{"confidence":78}'),
        {"choices": []},
        {},
        [],
        ConnectionError(f"bad key {KEY}"),
    ],
)
def test_nonsense_is_never_a_yes(bad):
    advisor, sent = advisor_with(*[bad] * TRIES)
    verdict = advisor.judge({})
    assert verdict.approve is None
    assert KEY not in verdict.reason
    assert len(sent) == TRIES


def test_a_wrong_key_is_not_tried_again():
    advisor, sent = advisor_with(urllib.error.HTTPError("https://x", 401, "no", None, None))
    assert advisor.judge({}).reason == "HTTP 401"
    assert len(sent) == 1


def test_the_answer_arrives_from_its_own_thread():
    advisor, _ = advisor_with(GOOD)
    advisor.ask(7, {})
    deadline = time.monotonic() + 5
    while (verdict := advisor.answer(7)) is None and time.monotonic() < deadline:
        time.sleep(0.01)
    assert verdict.approve is True
    assert advisor.answer(7) is None


def test_text_around_the_json_is_ignored():
    assert read_reply(reply('<think>{no}</think>```json\n{"approve":false,"confidence":5,"reason":"a\\n b"}```')) == (
        *(False, 5.0),
        "a b",
    )


def test_unknown_price_counts_in_full():
    assert price_of(reply("", cost_milli_idr=1700)) == 1.7
    assert price_of(reply("")) == price_of({}) == RESERVE


# --- settings


def test_the_live_profile_needs_a_key(tmp_path):
    live = load_config("live")
    assert live.ai.enabled and live.ai.daily_limit_idr == 200 and live.ai.without_answer == "skip"
    with pytest.raises(ConfigError, match="NUSAGATE_KEY"):
        cli.make_advisor(live, {})
    assert cli.make_advisor(load_config("demo"), {}) is None


@pytest.mark.parametrize(
    "ai",
    [
        {"daily_limit_idr": 0},
        {"daily_limit_idr": "200"},
        {"timeout_s": 60},
        {"without_answer": "maybe"},
        {"enabled": 1},
        {"url": "http://x"},
        {"kunci": "x"},
    ],
)
def test_impossible_ai_settings(tmp_path, ai):
    with pytest.raises(ConfigError):
        parse_config("x", {"account": "demo", "symbols": {"BTCUSD": {"A": "trade"}}, "ai": ai}, tmp_path)


@pytest.mark.parametrize(("answer", "words"), [(GOOD, "[OK   ] AI"), (TimeoutError("slow"), "[GAGAL] AI")])
def test_check_asks_a_real_question(tmp_path, answer, words):
    _, broker, _ = make_bot(tmp_path, first_signal().time)
    lines = []
    check(make_config(tmp_path), {}, broker, None, Report(lines.append), advisor_with(*[answer] * TRIES)[0])
    assert words in "\n".join(lines)


# --- trouble while the AI is thinking


def waiting_bot(tmp_path, oracle):
    """A bot that has just asked the AI about a signal of engine B."""
    signal = first_signal()
    broker = Shaky(signal.time - 60)
    config = replace(make_config(tmp_path, {"B": "trade"}), ai=Ai(enabled=True))
    bot, _, inbox = make_bot(tmp_path, broker.now, broker, config=config)
    bot.advisor = oracle
    bot.step()
    go(bot, broker, signal.time + 3)
    assert len(oracle.questions) == 1
    assert broker.sent == 0
    return bot, broker, inbox, signal


def outcome(bot):
    signal = bot.journal.signals(0, 1 << 40)[-1]
    return signal["decision"], signal["reason"]


def test_restart_while_waiting_drops_the_signal(tmp_path):
    bot, broker, _, signal = waiting_bot(tmp_path, Oracle(YES, looks=10))
    bot.journal.close()
    oracle = Oracle(YES)
    again, _, _ = make_bot(tmp_path, broker.now, broker, config=bot.config)
    again.advisor = oracle
    go(again, broker, signal.time + 200, every=5)
    assert outcome(again) == ("missed", "late")
    assert not oracle.questions and broker.sent == 0
    assert again.ai_spent(broker.now) == TRIES * RESERVE  # the lost answer was perhaps billed


def test_connection_lost_while_waiting(tmp_path, monkeypatch):
    bot, broker, _, signal = waiting_bot(tmp_path, Oracle(YES, looks=2))
    positions = broker.positions
    monkeypatch.setattr(broker, "positions", lambda: (_ for _ in ()).throw(BrokerError("putus")))
    go(bot, broker, signal.time + 20, every=5)
    monkeypatch.setattr(broker, "positions", positions)
    go(bot, broker, signal.time + 110, every=5)
    assert outcome(bot)[0] == "entered"
    assert broker.sent == 1
    assert len(bot.advisor.questions) == 1


@pytest.mark.parametrize("change", ["paused", "spread"])
def test_rules_are_checked_again_after_the_answer(tmp_path, monkeypatch, change):
    """The answer takes seconds, and the owner or the market may have changed their mind."""
    bot, broker, _, signal = waiting_bot(tmp_path, Oracle(YES, looks=3))
    if change == "paused":
        bot.journal.set("paused", True)
    else:
        quote = broker.quote
        monkeypatch.setattr(broker, "quote", lambda s: replace(quote(s), ask=quote(s).bid + signal.distance))
    go(bot, broker, signal.time + 60, every=5)
    assert outcome(bot) == ("skipped", change)
    assert broker.sent == 0


def test_an_open_position_is_guarded_while_waiting(tmp_path):
    """The stop of an open position disappears while the AI is thinking about the next signal."""
    signal = first_signal()
    broker = Shaky(signal.time - 600)
    config = replace(make_config(tmp_path, {"B": "trade", "C": "trade"}), ai=Ai(enabled=True))
    bot, _, _ = make_bot(tmp_path, broker.now, broker, config=config)
    bot.advisor = Oracle(YES, looks=10**6)
    bot.step()
    price = broker.quote("BTCUSD").bid
    broker.open(Order("BTCUSD", 1, 0.01, price - 3000, MAGIC["C"], "lama"))
    go(bot, broker, signal.time + 3, every=30)
    assert bot.advisor.questions
    [ticket] = broker._holdings
    broker._holdings[ticket].position = replace(broker._holdings[ticket].position, stop=0.0)
    go(bot, broker, broker.now + 2)
    go(bot, broker, broker.now + 2)
    assert broker.positions()[0].stop > 0


def test_a_week_of_mixed_answers_and_broker_trouble(tmp_path):
    """Yes, no, silence and slow answers on top of lost and refused orders."""

    class Moody(Oracle):
        def ask(self, signal_id, data):
            super().ask(signal_id, data)
            self._left[signal_id] = signal_id % 5

        def answer(self, signal_id):
            self.verdict = (YES, NO, YES, SILENT)[signal_id % 4]
            return super().answer(signal_id)

    start = ts(2026, 11, 3)
    broker = Shaky(start)
    broker.open_answers = ["lost but filled", Result(REJECTED, detail="x"), Result(UNKNOWN), None] * 5
    bot, _, _ = make_bot(tmp_path, start, broker)
    bot.advisor = Moody(YES)

    def step():
        for _ in range(12):
            bot.step()
            broker.now += 10
        broker.now -= 120

    play(step, broker, start, ts(2026, 11, 6, 23))
    closed = bot.journal.closed()
    said = {t.signal_id: bot.journal.verdict(t.signal_id)["approve"] for t in closed}
    assert closed and set(said.values()) == {1}  # nothing without a yes
    assert len(said) == len(closed)  # and never twice
    assert {s["reason"] for s in bot.journal.signals(0, 1 << 40)} >= {"ai-no", "ai-off"}
    assert bot.journal.active() == [] and broker.positions() == []
