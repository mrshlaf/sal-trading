"""The `sal` command."""

from __future__ import annotations

import argparse
import getpass
import json
import logging
import os
import signal
import sys
import time
from collections.abc import Callable
from datetime import date
from pathlib import Path
from secrets import randbelow

from sal import __version__
from sal.broker.base import Broker, BrokerError, SetupError
from sal.config import ROOT, Config, ConfigError, load_config, load_secrets, save_secrets
from sal.core import clock
from sal.notify.telegram import Api, ConsoleMessenger, Telegram, TelegramError, find_token, strip_tags

STALE_AFTER = 180  # seconds without a heartbeat
OWNER_PATIENCE = 600  # seconds to wait for the code during `sal telegram`

log = logging.getLogger("sal")


def main(arguments: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    args = _parser().parse_args(arguments)
    try:
        return args.work(args) or 0
    except (ConfigError, SetupError, BrokerError, TelegramError, FileNotFoundError, ValueError) as error:
        print(f"GAGAL: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sal", description="Bot trading sal-trading")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(required=True, metavar="perintah")

    def add(name: str, work, text: str, profile: bool = True) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=text, description=text)
        sub.set_defaults(work=work)
        if profile:
            sub.add_argument("--profile", default="demo", help="nama file di folder config (demo, simulasi, atau live)")
        return sub

    add("check", check, "periksa semua sebelum bot jalan, tanpa mengirim order")
    add("run", run, "jalankan bot")
    add("status", status, "lihat keadaan bot yang sedang jalan")
    report = add("report", report_, "cetak laporan")
    report.add_argument("--day", type=date.fromisoformat, help="tanggal, contoh 2026-12-23")
    report.add_argument("--week", action="store_true")
    report.add_argument("--month", action="store_true")
    add("export", export, "tulis semua catatan ke CSV")
    add("pause", _order("jeda"), "berhenti buka posisi baru")
    add("resume", _order("lanjut"), "mulai buka posisi lagi")
    add("close", _order("tutup"), "tutup semua posisi lewat bot yang sedang jalan, lalu jeda")
    add("panic", panic, "tutup semua posisi bot langsung ke MT5, juga kalau bot mati")
    telegram = add("telegram", telegram_, "hubungkan bot Telegram")
    telegram.add_argument("--test", action="store_true", help="hanya kirim pesan percobaan")
    telegram.add_argument("--token-file", type=Path, help="baca token dari file, bukan dari ketikan")
    add("census", census, "tabel biaya spread tiap simbol di broker")
    page = add("dashboard", dashboard, "buka halaman pantau di browser (hanya di komputer ini)")
    page.add_argument("--port", type=int, default=8787)
    page.add_argument("--login", action="store_true", help="minta sandi, untuk halaman yang dibuka lewat nginx")
    word = add("web-password", web_password, "buat sandi baru untuk halaman pantau")
    word.add_argument("--send", metavar="ALAMAT", help="kirim alamat dan sandi ke Telegram, bukan ke layar ini")
    server = add("server-check", server_check_, "periksa server Linux tempat bot jalan, tanpa mengubah apa pun")
    units, address = os.environ.get("SAL_UNITS", "").split(), os.environ.get("SAL_PAGE")
    server.add_argument("--units", nargs="*", default=units, help="layanan yang harus hidup, bawaan: isi SAL_UNITS")
    server.add_argument("--page", default=address, help="alamat halaman pantau, bawaan: isi SAL_PAGE")
    server.add_argument("--send", action="store_true", help="kabari lewat Telegram kalau ada yang berubah")

    for name, work, text in (
        ("backtest", backtest_, "uji aturan pada data rekaman"),
        ("rehearse", rehearse, "gladi resik: bot lengkap memakai data rekaman"),
    ):
        sub = add(name, work, text)
        sub.add_argument("files", nargs="+", type=Path, help="file .parquet atau .csv.gz berurutan")
        sub.add_argument("--symbol", default="BTCUSD")
        sub.add_argument("--spread-bps", type=float, default=1.36, help="spread dalam 1/10.000 harga")
        sub.add_argument("--balance", type=float, default=1500)
        if name == "backtest":
            sub.add_argument("--engines", default="AB", help="mesin yang digabung, contoh AB atau ABC")
            sub.add_argument("--risk", type=float, help="persen per trade")
            sub.add_argument("--csv", type=Path, help="simpan semua trade ke file ini")
        else:
            sub.add_argument("--days", type=int, default=7, help="berapa hari terakhir yang dimainkan")
    data = add("download", download, "unduh harga M1 gratis dari arsip Binance", profile=False)
    data.add_argument("pair", help="contoh BTCUSDT")
    data.add_argument("first", help="bulan pertama, contoh 2025-01")
    data.add_argument("last", help="bulan terakhir, contoh 2026-11")
    return parser


# --- building blocks


def make_broker(config: Config, secrets: dict[str, str]) -> Broker:
    from sal.broker.mt5 import MT5Broker

    login = secrets.get("MT5_LOGIN")
    if login and not login.isdigit():
        raise ConfigError("MT5_LOGIN harus berisi angka")
    dedicated = secrets.get("MT5_DEDICATED") == "1"
    paper = config.account == "paper"
    if dedicated and paper:
        raise ConfigError("Simulasi boleh menumpang di terminal bot lain, jadi MT5_DEDICATED tidak boleh diisi")
    needed = [name for name in ("MT5_PATH", "MT5_LOGIN", "MT5_PASSWORD", "MT5_SERVER") if not secrets.get(name)]
    if dedicated and needed:
        raise ConfigError(f"MT5_DEDICATED=1 juga butuh {', '.join(needed)}")
    terminal = MT5Broker(
        list(config.symbols),
        demo=None if paper else not config.live,
        suffixes=config.suffixes,
        login=int(login) if login else None,
        password=secrets.get("MT5_PASSWORD"),
        server=secrets.get("MT5_SERVER"),
        path=secrets.get("MT5_PATH"),
        portable=secrets.get("MT5_PORTABLE") == "1",
        dedicated=dedicated,
        read_only=paper,
    )
    if not paper:
        return terminal
    from sal.broker.paper import PaperBroker

    return PaperBroker(terminal, config.folder / "paper.json", config.paper_balance)


def make_api(secrets: dict[str, str]):
    token = secrets.get("TELEGRAM_TOKEN")
    return Api(token, secrets.get("SAL_CA_BUNDLE")) if token else None


def owner_line(secrets: dict[str, str]) -> Callable[[str], object]:
    """Sends one message to the owner, for commands that work apart from the running bot."""
    api, owner = make_api(secrets), secrets.get("TELEGRAM_CHAT_ID")
    if api is None or not owner:
        raise ConfigError("Telegram belum diisi. Jalankan: sal telegram")
    options = {"chat_id": int(owner), "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}}
    return lambda text: api.call("sendMessage", text=text, **options)


def make_messenger(secrets: dict[str, str]):
    from sal.notify.cards import KEYBOARD, LABELS, MENU

    api, owner = make_api(secrets), secrets.get("TELEGRAM_CHAT_ID")
    if api is None or not owner:
        log.warning("Telegram belum diisi, pesan hanya masuk ke log. Isi dengan: sal telegram")
        return ConsoleMessenger()
    if not owner.isdigit():
        raise ConfigError("TELEGRAM_CHAT_ID harus angka (chat pribadi, bukan grup)")
    telegram = Telegram(api, int(owner), LABELS, KEYBOARD).start()
    telegram.show_menu(MENU)
    return telegram


def make_advisor(config: Config, secrets: dict[str, str]):
    from sal.runtime.advisor import Advisor

    if not config.ai.enabled:
        return None
    if not secrets.get("NUSAGATE_KEY"):
        raise ConfigError(f"[ai] menyala, tapi NUSAGATE_KEY belum ada di .env.{config.profile}")
    return Advisor(config.ai, secrets["NUSAGATE_KEY"], secrets.get("SAL_CA_BUNDLE"))


def open_journal(config: Config, read_only: bool = True):
    from sal.runtime.journal import Journal

    return Journal(config.folder / "journal.sqlite", read_only=read_only)


def _cards(config: Config, currency: str | None = None):
    from sal.notify.cards import Cards

    return Cards(config.label, currency or "USC", config.idr_rate)


def _say(text: str) -> None:
    print(strip_tags(text))


# --- commands


def check(args) -> int:
    from sal.check import Report
    from sal.check import check as inspect

    config, secrets = load_config(args.profile), load_secrets(args.profile)
    ok = inspect(
        config, secrets, make_broker(config, secrets), make_api(secrets), Report(), make_advisor(config, secrets)
    )
    print("\nSiap jalan." if ok else "\nPerbaiki dulu yang GAGAL.")
    return 0 if ok else 1


def run(args) -> int:
    from sal.runtime.bot import Bot
    from sal.runtime.lock import AlreadyRunning, SingleInstance
    from sal.runtime.logs import setup_logging

    config, secrets = load_config(args.profile), load_secrets(args.profile)
    private = [secrets.get(name, "") for name in ("TELEGRAM_TOKEN", "MT5_PASSWORD", "NUSAGATE_KEY")]
    setup_logging(config.folder / "logs", private)
    try:
        with SingleInstance(config.folder / "bot.lock"):
            messenger = make_messenger(secrets)
            journal = open_journal(config, read_only=False)
            broker = make_broker(config, secrets)
            confirm, advisor = secrets.get("LIVE_CONFIRM"), make_advisor(config, secrets)
            bot = Bot(config, broker, journal, messenger, live_confirm=confirm, advisor=advisor)

            def stop(*_: object) -> None:
                bot.stopping.set()

            for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
                if hasattr(signal, name):
                    signal.signal(getattr(signal, name), stop)
            log.info("sal-trading %s, profil %s", __version__, config.profile)
            try:
                bot.run()
            except SetupError as error:
                log.critical("%s", error)
                messenger.send(f"🚫 <b>Bot tidak bisa jalan</b>\n{error}")
                return 2
            finally:
                messenger.close()
                broker.disconnect()
                journal.close()
    except AlreadyRunning as error:
        print(error, file=sys.stderr)
        return 3
    return 0


def heartbeat(config: Config) -> dict | None:
    try:
        return json.loads((config.folder / "heartbeat.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def status(args) -> int:
    from sal import reports

    config = load_config(args.profile)
    beat = heartbeat(config)
    if beat is None:
        print(f"Bot profil {config.profile} belum pernah jalan.")
        return 1
    age = int(time.time()) - beat["time"]
    alive = age < STALE_AFTER
    cards = _cards(config, beat.get("currency"))
    journal = open_journal(config)
    state = "jalan" if alive else f"MATI sejak {cards_when(beat['time'])} WIB"
    print(f"Bot {config.profile}: {state}, broker {'tersambung' if beat['online'] else 'TERPUTUS'}")
    if beat.get("equity") is not None:
        print(f"Ekuitas {cards.money(beat['equity'])} ≈ {cards.rupiah(beat['equity'])}")
    flags = [text for key, text in (("paused", "dijeda"), ("halted", "rem drawdown aktif")) if journal.get(key)]
    print(f"Keadaan: {', '.join(flags) or 'siap mencari entry'}")
    for trade in journal.active():
        _say(cards.position(trade, None))
    today = clock.trading_day(int(time.time()))
    _say(cards.profit_table(reports.daily_rows(journal, today - 6, today), "Profit 7 hari"))
    return 0 if alive else 1


def cards_when(ts: int) -> str:
    from sal.notify.cards import when

    return when(ts)


def report_(args) -> int:
    from sal import reports
    from sal.notify.cards import day_text

    config = load_config(args.profile)
    journal, now = open_journal(config), int(time.time())
    day = clock.day_number(args.day) if args.day else reports.last_finished_day(now)
    if args.week:
        first, last = reports.week_of(day)
        title = f"Minggu {day_text(first)} - {day_text(last)}"
    elif args.month:
        first, last = reports.month_of(day)
        title = f"Bulan {clock.day_label(first):%m-%Y}"
    else:
        first = last = day
        title = f"Laporan {day_text(day)}"
    _say(
        _cards(config, (heartbeat(config) or {}).get("currency")).report(reports.summarize(journal, first, last), title)
    )
    return 0


def export(args) -> int:
    from sal import reports

    config = load_config(args.profile)
    for path in reports.export_csv(open_journal(config), config.folder / "exports"):
        print(path)
    return 0


def _order(name: str):
    def work(args) -> int:
        config = load_config(args.profile)
        beat = heartbeat(config)
        if beat is None or time.time() - beat["time"] > STALE_AFTER:
            print("Bot sedang tidak jalan. Untuk menutup posisi tanpa bot, pakai: sal panic", file=sys.stderr)
            return 1
        journal = open_journal(config, read_only=False)
        journal.push_command(name, "", int(time.time()))
        journal.close()
        print("Perintah diterima bot, hasilnya muncul di Telegram.")
        return 0

    return work


def panic(args) -> int:
    """Works without the running bot. Pauses first, so that nothing new is opened behind our back."""
    from sal.broker.base import FILLED

    config, secrets = load_config(args.profile), load_secrets(args.profile)
    if config.account == "paper":
        raise ConfigError("Simulasi tidak punya posisi di broker. Pakai: sal close --profile " + args.profile)
    if input(f"Tutup SEMUA posisi bot di profil {config.profile}? Ketik TUTUP: ").strip() != "TUTUP":
        print("Dibatalkan.")
        return 1
    journal = open_journal(config, read_only=False)
    journal.set("paused", True)
    broker = make_broker(config, secrets)
    broker.connect()
    left = 0
    for position in broker.positions():
        result = broker.close(position)
        left += result.status != FILLED
        print(f"{position.symbol} #{position.ticket}: {'tertutup' if result.status == FILLED else result.detail}")
    print("Selesai. Bot dijeda." if not left else f"{left} posisi BELUM tertutup, tutup lewat aplikasi MT5.")
    return 1 if left else 0


def telegram_(args) -> int:
    secrets = load_secrets(args.profile)
    if args.test:
        api, owner = make_api(secrets), secrets.get("TELEGRAM_CHAT_ID")
        if api is None or not owner:
            raise ConfigError("Telegram belum diisi. Jalankan: sal telegram")
        api.call("sendMessage", chat_id=int(owner), text="👋 Pesan percobaan dari sal-trading. Sudah tersambung.")
        print("Terkirim.")
        return 0
    if args.token_file:
        token = find_token(args.token_file.read_text(encoding="utf-8"))
    else:
        print("1. Buka @BotFather di Telegram, ketik /newbot, ikuti langkahnya.")
        print("   Pakai bot baru. Satu token tidak bisa dipakai dua program.")
        token = find_token(getpass.getpass("2. Tempel tokennya saja di sini (tidak akan terlihat): "))
    if token is None:
        raise ConfigError("Tidak ada token di situ. Bentuknya seperti 123456789:AAE...")
    api = make_api({**secrets, "TELEGRAM_TOKEN": token})
    try:
        name = api.call("getMe")["username"]
    except TelegramError as error:
        raise ConfigError(f"Token ditolak: {error}") from None
    code = f"{randbelow(10**6):06d}"
    print(f"3. Buka https://t.me/{name} dan kirim angka ini: {code}", flush=True)
    owner = find_owner(api, code)
    if owner is None:
        raise ConfigError(f"Tidak ada pesan yang cocok dalam {OWNER_PATIENCE // 60} menit. Jalankan lagi.")
    path = save_secrets(args.profile, {"TELEGRAM_TOKEN": token, "TELEGRAM_CHAT_ID": str(owner)})
    api.call("sendMessage", chat_id=owner, text="✅ Tersambung. Mulai sekarang bot hanya menuruti akun ini.")
    print(f"Tersimpan di {path.name}.")
    return 0


def find_owner(api, code: str, patience: int = OWNER_PATIENCE) -> int | None:
    """The private chat that sends us the code. Anybody could write to a bot, only the owner knows the code."""
    offset, deadline = 0, time.monotonic() + patience
    while time.monotonic() < deadline:
        for update in api.call("getUpdates", patience=30, timeout=20, offset=offset, allowed_updates=["message"]):
            offset = update["update_id"] + 1
            message = update.get("message") or {}
            if message.get("text", "").strip() == code and message["chat"]["type"] == "private":
                api.call("getUpdates", offset=offset)
                return message["chat"]["id"]
    return None


CENSUS = (
    *("BTCUSD", "ETHUSD", "XAUUSD", "XAGUSD", "USTEC", "US500", "US30", "DE30", "JP225", "USOIL", "UKOIL"),
    *("EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "USDCHF"),
)


def census(args) -> int:
    """Spread compared with how far the market moves in 15 minutes. Below 5% is cheap, above 10% is hopeless."""
    from dataclasses import replace

    from sal.core.indicators import Atr

    config, secrets = load_config(args.profile), load_secrets(args.profile)
    print("spread/10rb = spread per 10.000 harga, biaya = spread dibanding ATR M15\n")
    print(f"{'simbol':<10}{'spread':>10}{'spread/10rb':>13}{'ATR M15':>10}{'biaya':>8}{'lot min':>9}")
    for symbol in CENSUS:
        broker = make_broker(replace(config, symbols={symbol: {}}), secrets)
        try:
            broker.connect()
            atr = Atr()
            for bar in broker.bars(symbol, 500):
                atr.update(bar)
            quote, spec = broker.quote(symbol), broker.spec(symbol)
        except (SetupError, BrokerError) as error:
            print(f"{symbol:<10} {str(error)[:70]}")
            continue
        cost = quote.spread / atr.value if atr.value else 0
        share = quote.spread / quote.bid * 1e4
        print(f"{spec.name:<10}{quote.spread:>10.5g}{share:>13.2f}{atr.value:>10.5g}{cost:>8.1%}{spec.volume_min:>9g}")
    return 0


def backtest_(args) -> int:
    from dataclasses import asdict, replace

    from sal.backtest.report import full_report
    from sal.backtest.run import backtest
    from sal.data.minutes import Minutes

    limits = load_config(args.profile).limits
    if args.risk:
        limits = replace(limits, risk_per_trade=args.risk / 100)
    minutes = Minutes.read(*args.files)
    trades = backtest(args.symbol, minutes, args.spread_bps)
    first, last = clock.jakarta(minutes.time[0]), clock.jakarta(minutes.time[-1])
    print(f"{args.symbol} {first:%d-%m-%Y} sampai {last:%d-%m-%Y}, spread {args.spread_bps} per 10.000 harga\n")
    print(full_report(trades, args.engines.upper(), args.balance, limits))
    if args.csv:
        from sal.reports import write_csv

        write_csv(args.csv, [asdict(t) for t in trades])
        print(f"\n{args.csv}")
    return 0


def rehearse(args) -> int:
    """The real bot, a recorded market, and a clock that jumps from bar to bar."""
    import tempfile

    from sal.broker.replay import ReplayBroker, play
    from sal.data.minutes import Minutes
    from sal.runtime.bot import Bot
    from sal.runtime.journal import Journal

    class Screen(ConsoleMessenger):
        def send(self, text, buttons=None) -> None:
            print(f"--- {clock.jakarta(broker.now):%d-%m %H:%M} WIB")
            _say(text)

    config = load_config(args.profile)
    minutes = Minutes.read(*args.files)
    end = minutes.time[-1]
    start = end - args.days * clock.DAY
    if start - minutes.time[0] < 27 * clock.DAY:
        raise ValueError("Data harus dimulai minimal 27 hari sebelum hari pertama yang dimainkan")
    config = Config(**{**config.__dict__, "symbols": {args.symbol: config.symbols.get(args.symbol, {})}})
    logging.disable(logging.INFO)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        config = Config(**{**config.__dict__, "folder": Path(folder)})
        broker = ReplayBroker({args.symbol: minutes}, start, args.balance, args.spread_bps)
        journal = Journal(Path(folder) / "journal.sqlite", durable=False)
        bot = Bot(config, broker, journal, Screen(), clock_now=lambda: broker.now)
        play(bot.step, broker, start, end)
        journal.close()
    return 0


def download(args) -> int:
    from sal.data.binance import download as fetch

    print(fetch(args.pair.upper(), args.first, args.last, ROOT / "data" / "minutes"))
    return 0


def dashboard(args) -> int:
    from sal.dashboard.server import serve

    return serve(load_config(args.profile), args.port, args.login)


def web_password(args) -> int:
    from sal.dashboard.door import new_password

    config = load_config(args.profile)
    tell = owner_line(load_secrets(args.profile)) if args.send else None
    password = new_password(config.folder / "web.json")  # from here on the old one is worthless
    if tell is None:
        print(f"Sandi baru: {password}\nSandi lama tidak berlaku lagi.")
        return 0
    tell(
        f"🌐 <b>Halaman bot</b> · {config.label}\n{args.send}\nSandi: <code>{password}</code>\n"
        "Sekali masuk berlaku 30 hari. Halaman ini hanya bisa dilihat, tidak bisa mengubah bot."
    )
    print("Alamat dan sandi baru sudah dikirim ke Telegram.")
    return 0


def server_check_(args) -> int:
    from sal import server_check
    from sal.notify.cards import server_hello, server_news

    config, now = load_config(args.profile), time.time()
    found = server_check.look(config.folder, args.profile, args.units, args.page, now)
    for name, problem in found.items():
        print(f"{'GAGAL' if problem else 'OK':<6}{problem or name}")
    if not args.send:
        return int(any(found.values()))
    before = server_check.load(config.folder)
    broken, fixed, problems = server_check.news(found, before["problems"] if before else {}, now)
    if before is None:
        owner_line(load_secrets(args.profile))(server_hello(config.label, len(found)))
    elif broken or fixed:
        owner_line(load_secrets(args.profile))(server_news(config.label, broken, fixed))
    server_check.save(config.folder, now, problems)  # after the message, so one that got lost is sent again
    return 0


if __name__ == "__main__":
    sys.exit(main())
