"""The whole bot on recorded prices: it has to earn exactly what the backtest says, restarts included."""

import json
from dataclasses import replace

import pytest
from helpers import SPREAD_BPS, Inbox, btc_minutes, make_bot, make_config, ts

from sal import reports, server_check
from sal.backtest.run import backtest
from sal.broker.replay import play
from sal.core import clock
from sal.runtime.bot import Bot
from sal.runtime.journal import Journal

START, END = ts(2026, 10, 28), ts(2026, 11, 7, 23, 30)


def expected_trades(start, end):
    return [t for t in backtest("BTCUSD", btc_minutes(), SPREAD_BPS) if start < t.entry_time < end]


def assert_same_trades(expected, got):
    def key(t):
        return t.engine, t.trigger, t.side, t.entry_time - t.entry_time % 60, t.exit_time - t.exit_time % 60

    assert [key(t) for t in expected] == [key(t) for t in sorted(got, key=lambda t: (t.entry_time, t.engine))]
    by_key = {key(t): t for t in got}
    for t in expected:
        assert by_key[key(t)].r == pytest.approx(t.r, abs=2e-4)  # the stop is rounded to cents


@pytest.fixture(scope="module")
def played(tmp_path_factory):
    folder = tmp_path_factory.mktemp("bot")
    bot, broker, inbox = make_bot(folder, START)
    play(bot.step, broker, START, END)
    return bot, broker, inbox


def test_bot_equals_backtest(played):
    bot, _, inbox = played
    expected = expected_trades(START, END)
    assert len(expected) == 31
    assert_same_trades(expected, bot.journal.closed())
    assert inbox.containing("Error") == []


def test_balance_equals_the_journal(played):
    bot, broker, _ = played
    assert broker.balance - 100_000 == pytest.approx(sum(t.profit for t in bot.journal.closed()))


def test_every_trade_risked_the_planned_share(played):
    bot, _, _ = played
    for t in bot.journal.closed():
        assert 0.0033 < t.risk / 100_000 < 0.0037


def test_every_trade_is_announced_twice(played):
    bot, _, inbox = played
    count = len(bot.journal.closed())
    assert len(inbox.containing("OPEN POSITION")) == len(inbox.containing("TRANSAKSI SELESAI")) == count


def test_daily_exam_finds_no_difference(played):
    bot, _, _ = played
    checks = bot.journal.checks(0, 1 << 40)
    assert sum(c["matched"] for c in checks) > 60
    assert [c for c in checks if c["missing"] or c["extra"]] == []


def test_paper_trades_equal_real_trades(played):
    bot, _, _ = played
    last_checked = max(c["day"] for c in bot.journal.checks(0, 1 << 40))
    real = [t for t in bot.journal.closed() if clock.trading_day(t.exit_time) <= last_checked]
    paper = bot.journal.paper(0, last_checked)
    assert len(real) == len(paper)
    assert sum(t.r for t in real) == pytest.approx(sum(p["r"] for p in paper), abs=5e-3)


def test_report_compares_every_trade_with_the_rules(played):
    bot, _, inbox = played
    first, last = clock.trading_day(START), clock.trading_day(END) - 1
    period = reports.summarize(bot.journal, first, last)
    assert len(period.gaps) == period.total.trades == 31
    assert max(abs(gap) for gap in period.gaps) < 2e-4
    assert inbox.containing("Nyata dibanding hitungan")


def test_reports_are_sent_on_time_and_once(played):
    _, _, inbox = played
    days = [text.split("</b>")[0] for text in inbox.containing("<b>Laporan")]
    assert days == [
        f"🧾 <b>Laporan {name}"
        for name in (
            *("Rabu 28 Okt", "Kamis 29 Okt", "Jumat 30 Okt"),
            *("Senin 2 Nov", "Selasa 3 Nov", "Rabu 4 Nov", "Kamis 5 Nov", "Jumat 6 Nov"),
        )
    ]
    assert len(inbox.containing("Rekap minggu")) == len(inbox.containing("Batas wajar mulai dinilai")) == 2
    assert len(inbox.containing("Rekap bulan 10-2026")) == 1


def test_the_daily_report_lists_every_trade(played):
    bot, _, inbox = played
    lines = [line for text in inbox.containing("<b>Laporan") for line in text.splitlines() if line.startswith("• <b>")]
    last_day = clock.trading_day(END) - 1  # the last report is about Friday
    closed = [t for t in bot.journal.closed() if clock.trading_day(t.exit_time) <= last_day]
    assert len(lines) == len(closed)
    assert sum("kena SL" in line for line in lines) == sum(t.exit_reason == "stop" for t in closed) > 5
    assert all("R, " in line and bot.cards.currency in line for line in lines)


def test_evening_message_every_weekday(played):
    _, _, inbox = played
    texts = inbox.containing("Kabar malam")
    assert len(texts) == 8
    for text in texts:
        assert "Bot: jalan" in text and "Yang ditunggu" in text and "Sisa batas rugi hari ini" in text
        assert text.count("BTCUSD A ") == text.count("BTCUSD B ") == text.count("BTCUSD C ") == 1
        assert "Server" not in text  # nobody looks after a server here
    assert any("masih terbuka" in text for text in texts)
    assert any("kena SL" in text for text in texts)


def test_evening_message_comes_at_its_time(tmp_path):
    evening = ts(2026, 11, 4, 15, 45)  # Wednesday 22:45 in Jakarta
    bot, broker, inbox = make_bot(tmp_path, evening - 600, engines={"A": "trade", "C": "shadow"})
    bot.journal.set("paused", True)
    play(bot.step, broker, evening - 600, evening - 5)
    assert not inbox.containing("Kabar malam")
    play(bot.step, broker, evening - 5, evening + 1800)
    (text,) = inbox.containing("Kabar malam")
    assert "Belum ada entry hari ini." in text and "Bot: dijeda" in text
    assert "BTCUSD A" in text and "BTCUSD C" not in text  # an engine that only watches does not enter


def test_no_evening_message_in_the_weekend_or_when_switched_off(tmp_path):
    saturday = ts(2026, 11, 7, 12)
    bot, broker, inbox = make_bot(tmp_path / "a", saturday)
    play(bot.step, broker, saturday, saturday + 8 * 3600)
    assert not inbox.containing("Kabar malam")

    config = make_config(tmp_path / "b")
    config = replace(config, reports=replace(config.reports, evening=""))
    bot, broker, inbox = make_bot(tmp_path / "b", ts(2026, 11, 4, 15), config=config)
    play(bot.step, broker, ts(2026, 11, 4, 15), ts(2026, 11, 4, 17))
    assert not inbox.containing("Kabar malam")


def test_evening_message_tells_when_the_server_check_stopped(tmp_path):
    evening = ts(2026, 11, 4, 15, 45)
    bot, _, inbox = make_bot(tmp_path, evening)
    server_check.save(tmp_path, evening - 2 * 3600, {})
    bot.step()
    assert "Pemeriksa server berhenti" in inbox.containing("Kabar malam")[0]


def test_backup_and_heartbeat(played):
    bot, _, _ = played
    backups = sorted((bot.config.folder / "backups").iterdir())
    assert len(backups) == 11  # one per day, weekend included
    copy = Journal(backups[-1], read_only=True)
    assert copy.closed()
    copy.close()
    beat = json.loads((bot.config.folder / "heartbeat.json").read_text())
    assert beat["online"]
    assert END - beat["time"] < 1000
    assert set(beat["floating"]) == {t.tag for t in bot.journal.active()}
    assert beat["waiting"]["BTCUSD"]["engines"][0]["text"].startswith("A ")


def test_heartbeat_survives_trouble_with_the_details(tmp_path, monkeypatch):
    bot, broker, _ = make_bot(tmp_path, ts(2026, 11, 3))
    monkeypatch.setattr(bot, "waits", lambda now: 1 / 0)
    play(bot.step, broker, ts(2026, 11, 3), ts(2026, 11, 3, 0, 10))
    beat = json.loads((tmp_path / "heartbeat.json").read_text(encoding="utf-8"))
    assert beat["online"] and "waiting" not in beat


def test_csv_files(played):
    bot, _, _ = played
    files = {
        p.name: p.read_text(encoding="utf-8-sig") for p in reports.export_csv(bot.journal, bot.config.folder / "x")
    }
    assert set(files) == {"profit_harian.csv", "trades.csv", "signals.csv", "paper.csv"}
    assert len(files["trades.csv"].splitlines()) == 1 + len(bot.journal.closed())
    total = float(files["profit_harian.csv"].splitlines()[-1].split(",")[-1])
    assert total == pytest.approx(sum(t.profit for t in bot.journal.closed()), abs=0.05)


def test_restarts_change_nothing(tmp_path):
    """A new process every few bars, on the same journal, must neither miss nor repeat a trade."""
    start, end = ts(2026, 11, 3), ts(2026, 11, 5, 21, 30)
    bot, broker, _ = make_bot(tmp_path, start)
    steps = 0

    def step():
        nonlocal bot, steps
        steps += 1
        if steps % 7 == 0:
            bot.journal.close()
            journal = Journal(tmp_path / "journal.sqlite", durable=False)
            bot = Bot(bot.config, broker, journal, Inbox(), clock_now=lambda: broker.now)
        bot.step()

    play(step, broker, start, end)
    assert_same_trades(expected_trades(start, end), bot.journal.closed())


def test_shadow_engines_never_send_orders(tmp_path):
    start = ts(2026, 11, 3)
    bot, broker, _ = make_bot(tmp_path, start, engines={"A": "shadow", "B": "shadow", "C": "off"})
    play(bot.step, broker, start, start + 2 * clock.DAY)
    signals = bot.journal.signals(0, 1 << 40)
    assert {s["decision"] for s in signals} == {"shadow"}
    assert {s["engine"] for s in signals} == {"A", "B"}
    assert broker.balance == 100_000
    assert {p["engine"] for p in bot.journal.paper(0, 1 << 40)} == {"A", "B"}


def test_small_account_skips_and_says_so(tmp_path):
    from sal.broker.replay import ReplayBroker

    start = ts(2026, 11, 3)
    broker = ReplayBroker({"BTCUSD": btc_minutes()}, start, balance=300, spread_bps=SPREAD_BPS)
    bot, _, _ = make_bot(tmp_path, start, broker, config=make_config(tmp_path))
    play(bot.step, broker, start, start + 2 * clock.DAY)
    reasons = {s["reason"] for s in bot.journal.signals(0, 1 << 40)}
    assert "min-lot" in reasons
    assert all(t.risk <= 1.5 * 0.0035 * 301 for t in bot.journal.closed())
