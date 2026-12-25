"""Configuration, secrets, logs, lock, commands, reports and the terminal program."""

import csv
import json
import logging
import subprocess
import sys
import time
from pathlib import Path

import pytest
from helpers import DATA, make_bot, ts

from sal import cli, reports
from sal.broker.replay import play
from sal.config import ConfigError, clock_minutes, load_config, load_secrets, parse_config, save_secrets
from sal.core import clock
from sal.notify.cards import EXITS, REASONS, Cards, duration, num, signed
from sal.runtime.journal import Journal, TradeRow
from sal.runtime.lock import AlreadyRunning, SingleInstance
from sal.runtime.logs import archive_errors, last_errors, setup_logging

ROOT = Path(__file__).parent.parent
MINIMAL = {"account": "demo", "symbols": {"BTCUSD": {"A": "trade"}}}

# --- configuration


def test_shipped_profiles():
    demo, live = load_config("demo"), load_config("live")
    assert not demo.live
    assert {e: m for engines in demo.symbols.values() for e, m in engines.items() if m != "trade"} == {"D": "shadow"}
    assert live.live
    assert not live.armed
    assert [(s, e) for s, engines in live.symbols.items() for e, m in engines.items() if m == "trade"] == [
        ("BTCUSD", "A"),
        ("BTCUSD", "B"),
    ]
    assert live.limits.risk_per_trade == pytest.approx(0.0035)
    assert live.limits.max_drawdown == pytest.approx(0.15)


@pytest.mark.parametrize(
    ("change", "words"),
    [
        ({"account": "real"}, "account"),
        ({"symbols": {}}, "simbol"),
        ({"symbols": {"BTCUSD": {"X": "trade"}}}, "tidak dikenal"),
        ({"symbols": {"BTCUSD": {"D": "trade"}}}, "belum boleh order"),
        ({"symbols": {"BTCUSD": {"A": "on"}}}, "tidak dikenal"),
        ({"risk": {"risk_per_trade_pct": 3.5}}, "risk_per_trade_pct"),
        ({"risk": {"risk_per_trade_pct": "0.35"}}, "angka"),
        ({"risk": {"risk_per_trade": 0.35}}, "tidak dikenal"),
        ({"risk": {"max_drawdown_pct": 60}}, "max_drawdown_pct"),
        ({"typo": 1}, "typo"),
        ({"reports": {"daily": "6 pagi"}}, "Jam"),
        ({"reports": {"evening": "malam"}}, "Jam"),
        ({"idr_rate": 0}, "idr_rate"),
    ],
)
def test_bad_settings_stop_the_bot(tmp_path, change, words):
    with pytest.raises(ConfigError, match=words):
        parse_config("x", {**MINIMAL, **change}, tmp_path)


def test_armed_must_be_a_real_true(tmp_path):
    assert not parse_config("x", {**MINIMAL, "armed": "yes"}, tmp_path).armed


def test_the_paper_profile_cannot_reach_the_broker(tmp_path):
    paper = load_config("simulasi")
    assert (paper.account, paper.label, paper.live, paper.armed) == ("paper", "SIMULASI", False, False)
    assert paper.limits == load_config("demo").limits
    with pytest.raises(ConfigError, match="MT5_DEDICATED"):
        cli.make_broker(paper, {"MT5_DEDICATED": "1"})
    with pytest.raises(ConfigError, match="paper_balance"):
        parse_config("x", {**MINIMAL, "account": "paper", "paper_balance": 0}, tmp_path)


def test_local_file_wins_and_only_changes_what_it_names(tmp_path):
    folder = tmp_path / "config"
    folder.mkdir()
    (folder / "live.toml").write_text(
        'account = "live"\narmed = false\n[symbols.BTCUSD]\nA = "trade"\n[risk]\nmax_positions = 3\n', "utf-8"
    )
    assert not load_config("live", tmp_path).armed
    (folder / "live.local.toml").write_text("armed = true\nshared_account = true\n[risk]\nmax_positions = 2\n", "utf-8")
    config = load_config("live", tmp_path)
    assert (config.armed, config.shared_account, config.limits.max_positions) == (True, True, 2)
    assert config.mode("BTCUSD", "A") == "trade"
    with pytest.raises(ConfigError, match="shared_account"):
        parse_config("x", {**MINIMAL, "shared_account": "yes"}, tmp_path)


def test_clock_minutes():
    assert clock_minutes("06:05") == 365


def test_secrets_order_and_saving(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("TELEGRAM_TOKEN=dari-umum\nMT5_SERVER='Exness Trial'\n", encoding="utf-8")
    save_secrets("demo", {"TELEGRAM_TOKEN": "dari-demo", "MT5_LOGIN": "1"}, tmp_path)
    save_secrets("demo", {"MT5_LOGIN": "2"}, tmp_path)
    monkeypatch.setenv("MT5_PATH", "dari-sistem")
    secrets = load_secrets("demo", tmp_path)
    assert (secrets["TELEGRAM_TOKEN"], secrets["MT5_LOGIN"]) == ("dari-demo", "2")
    assert (secrets["MT5_SERVER"], secrets["MT5_PATH"]) == ("Exness Trial", "dari-sistem")
    assert (tmp_path / ".env.demo").read_text().count("MT5_LOGIN") == 1


def test_secret_files_are_ignored_by_git():
    rules = (ROOT / ".gitignore").read_text().splitlines()
    assert ".env" in rules
    assert ".env.*" in rules
    assert "!.env.example" in rules


# --- logs and lock


def test_logs_hide_secrets_and_keep_tracebacks(tmp_path):
    root = logging.getLogger()
    before = list(root.handlers), root.level, sys.excepthook
    token = "123456789:" + "A" * 35
    try:
        setup_logging(tmp_path, ["kata-sandi"], console=False)
        log = logging.getLogger("coba")
        log.info("biasa")
        try:
            raise RuntimeError(f"gagal dengan kata-sandi dan {token}")
        except RuntimeError:
            log.exception("pertama")
        log.warning("kedua")
        text = (tmp_path / "error.log").read_text(encoding="utf-8")
        assert "kata-sandi" not in text
        assert "123456789" not in text
        assert "RuntimeError: gagal dengan *** dan ***" in text
        assert "biasa" not in text
        entries = last_errors(tmp_path)
        assert len(entries) == 2
        assert "Traceback" in entries[0]
        assert "RuntimeError" in entries[0]
        archived = archive_errors(tmp_path)
        assert "pertama" in archived.read_text(encoding="utf-8")
        assert last_errors(tmp_path) == []
        log.error("sesudah arsip")
        assert len(last_errors(tmp_path)) == 1
    finally:
        for handler in list(root.handlers):
            root.removeHandler(handler)
            handler.close()
        root.handlers[:], root.level = before[0], before[1]
        sys.excepthook = before[2]


def test_two_bots_cannot_share_a_profile(tmp_path):
    code = (
        "import sys; from pathlib import Path; from sal.runtime.lock import *\n"
        "try:\n  SingleInstance(Path(sys.argv[1])).__enter__(); print('dapat')\n"
        "except AlreadyRunning: print('ditolak')"
    )

    def other_process():
        return subprocess.run([sys.executable, "-c", code, str(tmp_path / "x.lock")], capture_output=True, text=True)

    with SingleInstance(tmp_path / "x.lock"):
        assert other_process().stdout.strip() == "ditolak"
        with pytest.raises(AlreadyRunning):
            SingleInstance(tmp_path / "x.lock").__enter__()
    assert other_process().stdout.strip() == "dapat"


# --- words


def test_indonesian_numbers():
    assert (num(1234567.891), num(-0.004), signed(2), signed(-1234.5), num(0.5, 0)) == (
        *("1.234.567,89", "0,00", "+2,00", "-1.234,50"),
        "0",
    )
    assert (duration(59), duration(3600), duration(3720)) == ("0 menit", "1 jam", "1 jam 2 menit")


def test_every_reason_and_exit_has_words():
    source = "".join((ROOT / "sal" / p).read_text(encoding="utf-8") for p in ("runtime/bot.py", "core/risk.py"))
    source += (ROOT / "sal/core/engines.py").read_text(encoding="utf-8")
    import re

    used = set(re.findall(r'return "(?:skipped|missed)", "([a-z-]+)"', source))
    used |= set(re.findall(r'^\s+return "([a-z-]+)"$', source, re.M))
    assert used - set(REASONS) == set()
    assert {"stop", "time", "manual", "command", "no-stop"} <= set(EXITS)


# --- commands


@pytest.fixture(scope="module")
def traded(tmp_path_factory):
    """A bot in the middle of a session with an open position."""
    start = ts(2026, 11, 4, 12)
    bot, broker, inbox = make_bot(tmp_path_factory.mktemp("cmd"), start)
    play(bot.step, broker, start, start + 60 * 60 * 12)
    while not bot.journal.active():
        broker.advance(broker.now + 900 - broker.now % 900 + 2)
        bot.step()
    return bot, broker, inbox


def ask(traded, text):
    bot, _, inbox = traded
    before = len(inbox.texts)
    inbox.press(text)
    bot.step()
    return "\n".join(inbox.texts[before:])


@pytest.mark.parametrize(
    ("command", "words"),
    [
        ("status", ["DEMO", "Saldo", "Drawdown", "Sisa Kuota", "risiko terbuka"]),
        ("posisi", ["SL", "tutup"]),
        ("profit", ["Profit 7 hari", "Total"]),
        ("laporan", ["Laporan Rabu 4 Nov"]),
        ("kinerja", ["Minggu ini", "Bulan ini"]),
        ("sinyal", ["KENAPA BELUM ENTRY", "sedang punya posisi", "Sinyal hari ini"]),
        ("log", ["Tidak ada error"]),
        ("bersihkan", ["sudah kosong"]),
        ("bantuan", ["/status", "/stop"]),
        ("ngawur", ["tidak ada"]),
        ("/scan", ["SCAN PASAR", "BTCUSD", "Spread", "SNR tembus", "B Tembus SNR"]),
        ("/matrix", ["MATRIKS MULTI-TF", "M15", "H1", "H4", "kekuatan"]),
        ("/recap", ["REKAP KINERJA HARI INI", "Profit Factor", "Floating", "Sisa Kuota"]),
        ("/review", ["CEK POSISI", "Floating", "Jarak SL", "Tren H1"]),
        ("/report", ["Laporan hari ini", "Sinyal"]),
        ("/check", ["KENAPA BELUM ENTRY"]),
        ("/positions", ["SL", "tutup"]),
        ("/daily_profit", ["Profit 7 hari"]),
        ("/error", ["Tidak ada error"]),
        ("ya 123", ["kedaluwarsa"]),
        ("tutup 9999", ["sudah tidak terbuka"]),
    ],
)
def test_answers(traded, command, words):
    answer = ask(traded, command)
    for word in words:
        assert word in answer


def test_log_can_be_cleared_with_its_button(traded):
    bot, _, inbox = traded
    logs = bot.config.folder / "logs"
    logs.mkdir(exist_ok=True)
    (logs / "error.log").write_text("2026-11-05 01:00:00 WIB ERROR sal.bot: contoh masalah\n", encoding="utf-8")
    assert "contoh masalah" in ask(traded, "log")
    assert "diarsipkan" in ask(traded, inbox.buttons[-1][0][0][1])
    assert "Tidak ada error" in ask(traded, "log")
    assert len(list(logs.glob("error-*.log"))) == 1


def test_csv_command_sends_files(traded):
    ask(traded, "csv")
    assert {p.name for p in traded[2].files} >= {"trades.csv", "signals.csv"}


def test_pause_and_resume(traded):
    bot = traded[0]
    ask(traded, "jeda")
    assert bot.account_state().paused
    assert "dijeda" in ask(traded, "status")
    ask(traded, "lanjut")
    assert not bot.account_state().paused


def test_reset_needs_confirmation(traded):
    bot, _, inbox = traded
    bot.performance.day_value *= 1.02
    bot.performance.peak *= 1.05
    assert bot.account_state().day_change < -0.01
    assert "Reset penuh?" in ask(traded, "/reset")
    assert bot.account_state().day_change < -0.01
    assert "direset" in ask(traded, inbox.buttons[-1][0][0][1])
    assert bot.account_state().day_change == bot.account_state().drawdown == 0


def test_close_needs_confirmation_and_works_once(traded):
    bot, broker, inbox = traded
    ask(traded, "tutup")
    assert bot.journal.active()
    yes = inbox.buttons[-1][0][0][1]
    ask(traded, yes)
    broker.advance(broker.now + 5)
    bot.step()
    bot.step()
    assert bot.journal.active() == []
    assert bot.journal.closed()[-1].exit_reason == "command"
    assert bot.account_state().paused
    assert "kedaluwarsa" in ask(traded, yes)


def test_command_from_the_terminal(traded):
    bot, broker, inbox = traded
    other = Journal(bot.config.folder / "journal.sqlite")
    other.push_command("lanjut", "", broker.now)
    other.push_command("tutup", "", broker.now - 3600)  # forgotten yesterday, must not run today
    other.close()
    bot.step()
    assert not bot.account_state().paused
    assert "lanjut mencari" in inbox.texts[-1]


def test_waiting_text_covers_a_whole_week(traded):
    """The explanation must never crash, whatever the hour."""
    bot = traded[0]
    view = bot.streams["BTCUSD"]
    monday = ts(2026, 11, 9)
    texts = set()
    for moment in range(monday, monday + 7 * clock.DAY, 1800):
        for engine in "ABC":
            texts.add(bot.cards.waiting_for(engine, view.outlook(moment), moment, False).split(":")[0])
    assert texts == {"A Sesi New York", "B Tembus SNR", "C Silang EMA"}


# --- when to stop


def journal_with(tmp_path, results, first_start):
    """A journal with one closed BTC trade of engine B per (day, R)."""
    journal = Journal(tmp_path / "journal.sqlite", durable=False)
    journal.set("first_start", first_start)
    for i, (day, r) in enumerate(results):
        noon = clock.trading_day_start(day) + 12 * clock.HOUR
        number = journal.plan(
            **{"tag": f"t{i}", "symbol": "BTCUSD", "engine": "B", "trigger": "level-break", "side": 1, "lots": 0.01},
            **{"created_at": noon, "flat_at": noon, "wanted_price": 1.0, "stop": 0.9, "distance": 0.1},
            **{"spread": 0.0, "risk": 5.0},
        )
        journal.update(number, status="closed", exit_time=noon, profit=5 * r, r=r)
    return journal


def lost_trade(**values) -> TradeRow:
    """The first real trade: it was 1.28R ahead, and its stop was filled 88.73 points too low."""
    row = {
        **{"id": 1, "signal_id": 1, "tag": "sal-A", "symbol": "BTCUSD", "engine": "A", "trigger": "session-move"},
        **{"side": 1, "lots": 0.01, "status": "closed", "created_at": ts(2026, 12, 24, 15), "flat_at": 0},
        **{"wanted_price": 49_048.11, "stop": 48_374.02, "distance": 669.0, "spread": 5.0, "risk": 6.74, "ticket": 7},
        **{"entry_time": ts(2026, 12, 24, 15), "entry_price": 49_048.11, "closing": "", "note": ""},
        **{"exit_time": ts(2026, 12, 24, 19, 8), "exit_price": 48_285.29, "exit_reason": "stop"},
        **{"profit": -7.63, "costs": 0.0, "r": -1.13, "best_r": 1.28, "worst_r": -1.13},
    }
    return TradeRow(**{**row, **values})


def test_a_stop_that_was_filled_too_late():
    cards, late = Cards("LIVE", "USC"), lost_trade()
    assert reports.stop_slippage(late) == pytest.approx(0.1316, abs=1e-4)
    assert reports.stop_slippage(lost_trade(side=-1, entry_price=48_000.0, exit_price=48_400.0)) > 0
    assert "Selip SL" in cards.closed(late, reports.Tally())
    assert cards.trade_line(late) == (
        "• <b>A beli</b> 22.00–02.08: -1,13R, -7,63 USC (kena SL, sempat +1,28R, selip SL 0,13R)"
    )
    exact, by_clock = lost_trade(exit_price=48_374.02), lost_trade(exit_reason="time")
    assert reports.stop_slippage(exact) == 0 and reports.stop_slippage(by_clock) is None
    assert "Selip" not in cards.closed(exact, reports.Tally()) + cards.trade_line(exact) + cards.trade_line(by_clock)


def test_how_often_a_day_is_this_bad():
    assert reports.bad_days([lost_trade(r=-1.13), lost_trade(engine="B", r=-1.0)]) == 6
    assert reports.bad_days([lost_trade(r=-4.0)]) == 0.4
    assert reports.bad_days([lost_trade(r=-0.5)]) is None
    assert reports.bad_days([lost_trade(r=-3.0, engine="C")]) is None  # the table is about A and B only


@pytest.mark.parametrize(
    ("r", "states", "words"),
    [
        (1.0, ["ok", "ok"], "wajar"),
        (-1.0, ["check", "check"], "Periksa slip"),
        (-2.0, ["stop", "stop"], "Jeda bot"),
    ],
)
def test_results_outside_the_normal_range(tmp_path, r, states, words):
    last = clock.trading_day(ts(2026, 11, 27, 12))
    results = [(last - i, r) for i in range(20)]  # 20 trades within the last four weeks
    journal = journal_with(tmp_path, results, first_start=clock.trading_day_start(last - 60))
    found = reports.health(journal, last)
    assert [(x.weeks, x.trades, x.state) for x in found] == [(4, 20, states[0]), (8, 20, states[1])]
    assert words in Cards("DEMO").health(found)
    journal.close()


def test_normal_range_waits_for_four_weeks(tmp_path):
    last = clock.trading_day(ts(2026, 11, 27, 12))
    journal = journal_with(tmp_path, [(last, -40.0)], first_start=clock.trading_day_start(last - 20))
    assert reports.health(journal, last) == []
    assert "setelah bot jalan 4 minggu" in Cards("DEMO").health([])
    journal.close()


def test_normal_range_matches_the_research_table():
    with open(Path(__file__).parent.parent / "research" / "results" / "batas_wajar_AB.csv", encoding="utf-8") as file:
        rows = {int(row["minggu"]): row for row in csv.DictReader(file)}
    assert set(rows) == set(reports.NORMAL_RANGE)
    for weeks, (check, stop) in reports.NORMAL_RANGE.items():
        assert check == pytest.approx(float(rows[weeks]["R_5%_terburuk"]), abs=0.51)
        assert stop == pytest.approx(float(rows[weeks]["R_1%_terburuk"]), abs=0.51)


# --- the terminal program


@pytest.fixture
def home(tmp_path, monkeypatch, traded):
    """`sal` looks at the journal of the bot above."""
    monkeypatch.setenv("SAL_RUNTIME", str(tmp_path))
    folder = tmp_path / "demo"
    traded[0].journal.backup(folder / "journal.sqlite")
    beat = {"time": int(time.time()), "online": True, "equity": 1500.0, "currency": "USC"}
    (folder / "heartbeat.json").write_text(json.dumps(beat))
    return folder


def test_status_alive_and_dead(home, capsys):
    assert cli.main(["status"]) == 0
    assert "Bot demo: jalan" in capsys.readouterr().out
    beat = json.loads((home / "heartbeat.json").read_text())
    (home / "heartbeat.json").write_text(json.dumps({**beat, "time": beat["time"] - 600}))
    assert cli.main(["status"]) == 1
    assert "MATI" in capsys.readouterr().out


def test_report_and_export(home, capsys):
    assert cli.main(["report", "--day", "2026-11-04"]) == 0
    assert "Laporan Rabu 4 Nov" in capsys.readouterr().out
    assert cli.main(["report", "--day", "2026-11-04", "--month"]) == 0
    assert "Bulan 11-2026" in capsys.readouterr().out
    assert cli.main(["export"]) == 0
    assert (home / "exports" / "trades.csv").is_file()


def test_pause_from_the_terminal(home, capsys):
    assert cli.main(["pause"]) == 0
    journal = Journal(home / "journal.sqlite")
    assert journal.take_commands(int(time.time())) == [("jeda", "")]
    journal.close()


def test_no_journal_yet(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SAL_RUNTIME", str(tmp_path))
    assert cli.main(["status"]) == 1
    assert cli.main(["report"]) == 2
    assert "Belum ada jurnal" in capsys.readouterr().err


def test_unknown_profile(capsys):
    assert cli.main(["status", "--profile", "xyz"]) == 2
    assert "konfigurasi tidak ada" in capsys.readouterr().err


def test_backtest_and_rehearsal(capsys, tmp_path):
    fixture = str(DATA / "btc-2026-09-20.csv.gz")
    assert cli.main(["backtest", fixture, "--csv", str(tmp_path / "t.csv")]) == 0
    assert "B Tembus SNR" in capsys.readouterr().out
    assert len((tmp_path / "t.csv").read_text(encoding="utf-8-sig").splitlines()) > 150
    try:
        assert cli.main(["rehearse", fixture, "--days", "2"]) == 0
    finally:
        logging.disable(logging.NOTSET)
    assert "Bot hidup" in capsys.readouterr().out
