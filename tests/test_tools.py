"""The helpers around the bot: pre-flight check, Telegram setup, emergency close, spread census, downloads."""

import hashlib
import io
import json
import urllib.error
import zipfile
from dataclasses import replace
from types import SimpleNamespace

import pytest
from helpers import SPREAD_BPS, btc_minutes, make_config, ts

from sal import cli
from sal.broker.base import MAGIC, BrokerError, Order, SetupError
from sal.broker.replay import ReplayBroker
from sal.check import Report, check
from sal.config import parse_config
from sal.dashboard.door import Door
from sal.data import binance
from sal.notify.telegram import TelegramError
from sal.runtime.journal import Journal

NOW = ts(2026, 11, 4, 15)
TOKEN = "123456789:" + "A" * 35


class Terminal(ReplayBroker):
    """A replay broker that can also be broken or switched off."""

    def __init__(self, balance=1500.0, start=NOW, algo=True, error=None):
        super().__init__({"BTCUSD": btc_minutes()}, start, balance, SPREAD_BPS)
        self.algo, self.error = algo, error

    def connect(self):
        if self.error:
            raise self.error

    def account(self):
        return replace(super().account(), can_trade=self.algo)


# --- sal check


def inspect(tmp_path, broker, config=None, telegram=None, secrets=None):
    lines = []
    ok = check(config or make_config(tmp_path), secrets or {}, broker, telegram, Report(lines.append))
    return ok, "\n".join(lines)


def test_check_passes_and_shows_the_lot(tmp_path):
    ok, text = inspect(tmp_path, Terminal())
    assert ok
    assert "Algo Trading menyala" in text
    assert text.count("lot 0.0") == 3  # one line per engine
    assert "Telegram belum diisi" in text


def test_check_tells_how_much_money_is_needed(tmp_path):
    ok, text = inspect(tmp_path, Terminal(balance=100))
    assert ok  # too little money is a warning, the bot can still practise
    assert "modal kurang. Butuh minimal" in text


@pytest.mark.parametrize(
    ("broker", "words"),
    [
        ({"algo": False}, "Algo Trading mati"),
        ({"error": SetupError("terminal login ke akun uang asli")}, "akun uang asli"),
        ({"error": BrokerError("IPC timeout")}, "IPC timeout"),
        ({"start": ts(2026, 9, 21)}, "riwayat M15 baru"),
    ],
)
def test_check_fails_with_a_reason(tmp_path, broker, words):
    ok, text = inspect(tmp_path, Terminal(**broker))
    assert not ok
    assert "[GAGAL]" in text
    assert words in text


def test_check_reports_a_bad_token(tmp_path):
    def call(method):
        raise TelegramError("Unauthorized", 401)

    ok, text = inspect(tmp_path, Terminal(), telegram=SimpleNamespace(call=call))
    assert not ok
    assert "Unauthorized" in text


@pytest.mark.parametrize(("armed", "confirm", "words"), [(True, "1000001", "UANG ASLI"), (True, "7", "terkunci")])
def test_check_says_whether_real_money_is_unlocked(tmp_path, armed, confirm, words):
    data = {"account": "live", "armed": armed, "symbols": {"BTCUSD": {"A": "trade"}}}
    config = parse_config("live", data, tmp_path)
    _, text = inspect(tmp_path, Terminal(), config, secrets={"LIVE_CONFIRM": confirm})
    assert words in text


# --- sal telegram


class FakeTelegram:
    """Answers getUpdates from a list and remembers what was sent."""

    def __init__(self, updates):
        self.updates, self.sent = updates, []

    def call(self, method, patience=20, **values):
        if method == "getMe":
            return {"username": "contoh_bot"}
        if method == "getUpdates":
            return [u for u in self.updates if u["update_id"] >= values["offset"]]
        self.sent.append(values)
        return {}


def update(number, text, chat, kind="private"):
    return {"update_id": number, "message": {"text": text, "chat": {"id": chat, "type": kind}}}


def test_only_the_private_chat_with_the_code_becomes_the_owner():
    api = FakeTelegram([update(1, "000000", 5), update(2, "123456", 6, "group"), update(3, "123456", 7)])
    assert cli.find_owner(api, "123456") == 7
    assert cli.find_owner(FakeTelegram([]), "123456", patience=0) is None


def test_telegram_setup_from_a_file(tmp_path, monkeypatch, capsys):
    message = f"Done! You will find it at t.me/contoh_bot.\n\nUse this token to access the HTTP API:\n{TOKEN}\nKeep it."
    (tmp_path / "token").write_text(message)
    api, saved = FakeTelegram([update(1, "000042", 7)]), {}
    monkeypatch.setattr(cli, "make_api", lambda secrets: api)
    monkeypatch.setattr(cli, "randbelow", lambda _: 42)
    monkeypatch.setattr(cli, "load_secrets", lambda profile: {})
    monkeypatch.setattr(cli, "save_secrets", lambda profile, new: saved.update(new) or tmp_path / ".env.demo")
    assert cli.main(["telegram", "--token-file", str(tmp_path / "token")]) == 0
    assert saved == {"TELEGRAM_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": "7"}
    assert api.sent[0]["chat_id"] == 7
    assert TOKEN not in capsys.readouterr().out


def test_page_password_is_shown_or_sent(tmp_path, monkeypatch, capsys):
    sent = []
    api = SimpleNamespace(call=lambda method, **values: sent.append((method, values)))
    monkeypatch.setattr(cli, "load_config", lambda _: make_config(tmp_path))
    monkeypatch.setattr(cli, "load_secrets", lambda _: {"TELEGRAM_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": "42"})
    monkeypatch.setattr(cli, "make_api", lambda secrets: api if secrets else None)

    assert cli.main(["web-password"]) == 0
    shown = capsys.readouterr().out.splitlines()[0].rpartition(" ")[2]
    assert Door(tmp_path / "web.json").enter("a", shown) and not sent

    assert cli.main(["web-password", "--send", "https://203.0.113.7"]) == 0
    method, values = sent[0]
    password = values["text"].partition("<code>")[2].partition("</code>")[0]
    assert method == "sendMessage" and values["chat_id"] == 42 and "https://203.0.113.7" in values["text"]
    assert password not in capsys.readouterr().out
    assert Door(tmp_path / "web.json").enter("a", password)
    assert not Door(tmp_path / "web.json").enter("a", shown)

    monkeypatch.setattr(cli, "load_secrets", lambda _: {})
    assert cli.main(["web-password", "--send", "https://203.0.113.7"]) == 2
    assert Door(tmp_path / "web.json").enter("a", password)  # nothing changed


def test_nonsense_is_not_accepted_as_a_token(tmp_path, monkeypatch, capsys):
    (tmp_path / "token").write_text("halo")
    monkeypatch.setattr(cli, "load_secrets", lambda profile: {})
    assert cli.main(["telegram", "--token-file", str(tmp_path / "token")]) == 2
    assert "Tidak ada token" in capsys.readouterr().err


# --- sal panic, sal census


def test_panic_closes_everything_and_pauses(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SAL_RUNTIME", str(tmp_path))
    broker = Terminal()
    for engine, side in (("A", 1), ("B", -1)):
        price = broker.quote("BTCUSD").bid
        broker.open(Order("BTCUSD", side, 0.01, price - side * 1000, MAGIC[engine], f"sal-{engine}"))
    monkeypatch.setattr(cli, "make_broker", lambda config, secrets: broker)
    monkeypatch.setattr("builtins.input", lambda _: "tidak")
    assert cli.main(["panic"]) == 1
    assert len(broker.positions()) == 2
    monkeypatch.setattr("builtins.input", lambda _: "TUTUP")
    assert cli.main(["panic"]) == 0
    assert broker.positions() == []
    journal = Journal(tmp_path / "demo" / "journal.sqlite", read_only=True)
    assert journal.get("paused") is True
    journal.close()


def test_census_lists_cost_and_skips_unknown_symbols(monkeypatch, capsys):
    def make(config, secrets):
        (symbol,) = config.symbols
        return Terminal(error=None if symbol == "BTCUSD" else SetupError(f"Simbol {symbol} tidak ada"))

    monkeypatch.setattr(cli, "make_broker", make)
    assert cli.main(["census"]) == 0
    lines = capsys.readouterr().out.splitlines()
    first, *others = lines[3:]
    assert first.split()[0] == "BTCUSD"
    assert first.split()[2] == "1.36"
    assert all("tidak ada" in line for line in others)


def test_dedicated_terminal_needs_all_details(monkeypatch, capsys):
    monkeypatch.setattr(cli, "load_secrets", lambda profile: {"MT5_DEDICATED": "1", "MT5_LOGIN": "777"})
    assert cli.main(["check"]) == 2
    assert "MT5_PATH, MT5_PASSWORD, MT5_SERVER" in capsys.readouterr().err


# --- sal download


def archive(rows, header=False):
    lines = ["open_time,open,high,low,close,volume,more"] if header else []
    lines += [",".join(str(x) for x in (*row, 5, 0)) for row in rows]
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w") as z:
        z.writestr("month.csv", "\n".join(lines))
    return body.getvalue()


@pytest.fixture
def internet(monkeypatch):
    files = {}

    def fetch(url):
        name = url.rsplit("/", 1)[1]
        if name not in files:
            raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
        return files[name]

    def publish(month, body, checksum=None):
        name = f"BTCUSDT-1m-{month}.zip"
        files[name] = body
        files[name + ".CHECKSUM"] = f"{checksum or hashlib.sha256(body).hexdigest()}  {name}".encode()

    monkeypatch.setattr(binance, "_fetch", fetch)
    return publish


def test_download_joins_months_and_cleans(internet, tmp_path, capsys):
    pd = pytest.importorskip("pandas")
    old, new = ts(2024, 12, 31, 23, 58), ts(2025, 1, 1)
    # milliseconds until 2024, microseconds and a header since 2025
    internet("2024-12", archive([(old * 1000, 100, 101, 99, 100), (old * 1000, 100, 101, 99, 100)]))
    bars = [(100, 101, 99, 100), (100, 110, 100, 110), (100, 101, 99, 100), (100, 98, 99, 100), (100, 102, 100, 101)]
    internet("2025-01", archive([((new + 60 * i) * 10**6, *bar) for i, bar in enumerate(bars)], header=True))
    path = binance.download("BTCUSDT", "2024-12", "2025-02", tmp_path)
    assert "2025-02" in capsys.readouterr().out  # a month that does not exist yet
    frame = pd.read_parquet(path)
    seconds = [int(t.timestamp()) for t in frame.index]
    # gone: the duplicate, the one-minute spike to 110, and the bar whose high is below its close
    assert seconds == [old, new, new + 120, new + 240]
    assert list(frame.c) == [100, 100, 100, 101]


def test_damaged_download_is_refused(internet, tmp_path):
    internet("2025-01", archive([(ts(2025, 1, 1) * 10**6, 1, 1, 1, 1)]), checksum="0" * 64)
    with pytest.raises(ValueError, match="checksum"):
        binance.download("BTCUSDT", "2025-01", "2025-01", tmp_path)


def test_months():
    assert list(binance.months("2025-11", "2026-02")) == [(2025, 11), (2025, 12), (2026, 1), (2026, 2)]


# --- the daily report survives missing prices


def test_report_goes_out_even_when_old_prices_are_missing(tmp_path, monkeypatch):
    from helpers import make_bot

    from sal.runtime import bot as module

    start = ts(2026, 11, 4, 22)  # 05:00 in Jakarta
    bot, broker, inbox = make_bot(tmp_path, start)
    bot.step()
    bot.journal.set("report:daily", bot.journal.get("report:daily") - 1)

    def nothing(*_):
        raise BrokerError("copy_rates_range: No history")

    monkeypatch.setattr(module, "replay_day", nothing)
    for second in range(3600, 3600 + 60 * module.REPORT_TRIES, 5):
        broker.advance(start + second)
        bot.step()
        assert bot.online
    assert len(inbox.containing("<b>Laporan Rabu 4 Nov")) == 1
    assert len(inbox.containing("tanpa hitung ulang")) == 1
    assert json.loads((bot.config.folder / "heartbeat.json").read_text())["online"]
