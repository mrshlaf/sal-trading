"""Answers to Telegram commands, and to `sal pause`, `sal resume` and `sal close` from the terminal."""

from __future__ import annotations

import logging
import secrets
from typing import TYPE_CHECKING

from sal import reports
from sal.core import clock
from sal.notify.cards import HELP, REASONS, day_text
from sal.runtime.logs import archive_errors, last_errors

if TYPE_CHECKING:
    from sal.runtime.bot import Bot

log = logging.getLogger("sal.perintah")

CONFIRM_SECONDS = 120


class Commands:
    def __init__(self, bot: Bot) -> None:
        self.bot = bot
        self._waiting: dict[str, tuple[str, str, int]] = {}  # code -> (action, argument, expires)
        self._actions = {
            "start": self.help,
            "bantuan": self.help,
            "help": self.help,
            "status": self.status,
            "posisi": self.positions,
            "profit": self.profit,
            "laporan": self.report,
            "kinerja": self.performance,
            "sinyal": self.why_no_entry,
            "log": self.log,
            "bersihkan": self.clear_log,
            "csv": self.csv,
            "jeda": self.pause,
            "lanjut": self.resume,
            "tutup": self.close,
            "ya": self.confirm,
            "batal": self.cancel,
        }

    def handle(self, name: str, argument: str, now: int, trusted: bool = False) -> None:
        """`trusted` commands come from the terminal of this computer and skip the confirmation."""
        action = self._actions.get(name)
        if action is None:
            self._say("Perintah itu tidak ada.\n\n" + HELP)
            return
        log.info("Perintah %s", name)
        if trusted and name in ("tutup", "lanjut"):
            self._execute(name, argument, now)
        else:
            action(argument, now)

    def _say(self, text: str, buttons=None) -> None:
        self.bot.messenger.send(text, buttons)

    # --- reading

    def help(self, _: str, now: int) -> None:
        self._say(HELP)

    def state_text(self) -> str:
        bot, journal = self.bot, self.bot.journal
        if not bot.online:
            return "tidak tersambung ke broker, terus mencoba"
        if journal.get("halted"):
            return "rem drawdown aktif, tidak buka posisi baru"
        if journal.get("paused"):
            return "dijeda, tidak buka posisi baru"
        if bot.config.watch_only:
            return "hanya memantau, tidak bisa mengirim order"
        if not bot.may_trade():
            return "hanya mencatat sinyal, uang asli belum diizinkan"
        return "jalan"

    def status(self, _: str, now: int) -> None:
        bot = self.bot
        state = bot.account_state()
        self._say(
            bot.cards.status(
                account=bot.account,
                state=self.state_text(),
                day_change=state.day_change,
                drawdown=state.drawdown,
                limits=bot.config.limits,
                open_trades=state.open_positions,
                open_risk=state.open_risk,
                today=bot.today(now),
                now=now,
            )
        )

    def positions(self, _: str, now: int) -> None:
        trades = self.bot.journal.active()
        if not trades:
            self._say("📌 Tidak ada posisi terbuka.")
            return
        text = "\n\n".join(self.bot.cards.position(t, self.bot.positions.get(t.ticket)) for t in trades)
        self._say(text, [[(f"Tutup {t.symbol} {t.engine}", f"/tutup {t.id}")] for t in trades])

    def profit(self, _: str, now: int) -> None:
        today = clock.trading_day(now)
        rows = reports.daily_rows(self.bot.journal, today - 6, today)
        self._say(self.bot.cards.profit_table(rows, "Profit 7 hari"))

    def report(self, _: str, now: int) -> None:
        day = reports.last_finished_day(now)
        while clock.day_label(day).weekday() >= 5:
            day -= 1
        period = reports.summarize(self.bot.journal, day, day)
        self._say(self.bot.cards.report(period, f"Laporan {day_text(day)}"))

    def performance(self, _: str, now: int) -> None:
        today, journal, cards = clock.trading_day(now), self.bot.journal, self.bot.cards
        monday, sunday = reports.week_of(today)
        self._say(cards.report(reports.summarize(journal, monday, sunday), "Minggu ini"))
        self._say(cards.report(reports.summarize(journal, *reports.month_of(today)), "Bulan ini"))
        self._say(cards.health(reports.health(journal, reports.last_finished_day(now))))

    def why_no_entry(self, _: str, now: int) -> None:
        bot, cards = self.bot, self.bot.cards
        lines = ["🔎 <b>Kenapa belum entry?</b>", f"Bot: {self.state_text()}"]
        state = bot.account_state()
        if state.day_change <= -bot.config.limits.daily_loss:
            lines.append(REASONS["daily-loss"].capitalize())
        held = {(t.symbol, t.engine) for t in bot.journal.active()}
        for symbol, modes in bot.config.symbols.items():
            stream = bot.streams.get(symbol)
            if stream is None or stream.last_bar is None:
                lines.append(f"\n<b>{symbol}</b>: data harga belum siap")
                continue
            view = stream.outlook(now)
            lines.append(f"\n<b>{symbol}</b> {cards.price(view.close)}")
            for engine, mode in modes.items():
                if mode != "off":
                    text = cards.waiting_for(engine, view, now, (symbol, engine) in held)
                    lines.append(text + (" (catat saja)" if mode == "shadow" else ""))
        start = clock.trading_day_start(clock.trading_day(now))
        lines += ["\n<b>Sinyal hari ini</b>", cards.signals_today(bot.journal.signals(start, now))]
        self._say("\n".join(lines))

    def log(self, _: str, now: int) -> None:
        entries = last_errors(self.bot.config.folder / "logs", 6)
        self._say(self.bot.cards.log(entries), [[("Bersihkan log", "/bersihkan")]] if entries else None)

    def csv(self, _: str, now: int) -> None:
        files = reports.export_csv(self.bot.journal, self.bot.config.folder / "exports")
        for path in files:
            self.bot.messenger.send_file(path, path.name)

    # --- changing something

    def clear_log(self, _: str, now: int) -> None:
        target = archive_errors(self.bot.config.folder / "logs")
        self._say(f"🧯 Log error diarsipkan ke {target.name}." if target else "🧯 Log error sudah kosong.")

    def pause(self, _: str, now: int) -> None:
        self.bot.journal.set("paused", True)
        self._say("⏸ Bot dijeda. Tidak ada posisi baru, posisi yang ada tetap dijaga.")

    def resume(self, argument: str, now: int) -> None:
        if self.bot.journal.get("halted"):
            self._ask(
                "lanjut", argument, "Rem drawdown sedang aktif. Yakin mau lanjut dan mengukur ulang dari sini?", now
            )
        else:
            self._execute("lanjut", argument, now)

    def close(self, argument: str, now: int) -> None:
        trades = self.bot.journal.active()
        if argument.isdigit():
            trade = next((t for t in trades if t.id == int(argument)), None)
            if trade is None:
                self._say("Posisi itu sudah tidak terbuka.")
                return
            self._ask("tutup", argument, f"Tutup {trade.symbol} mesin {trade.engine} sekarang?", now)
        else:
            self._ask("tutup", "", f"Tutup semua posisi ({len(trades)}) dan jeda bot?", now)

    def _ask(self, action: str, argument: str, question: str, now: int) -> None:
        self._waiting = {code: item for code, item in self._waiting.items() if item[2] > now}
        code = secrets.token_hex(4)
        self._waiting[code] = (action, argument, now + CONFIRM_SECONDS)
        self._say(f"❓ {question}", [[("Ya", f"/ya {code}"), ("Batal", f"/batal {code}")]])

    def confirm(self, code: str, now: int) -> None:
        action, argument, expires = self._waiting.pop(code, ("", "", 0))
        if expires <= now:
            self._say("Konfirmasi sudah kedaluwarsa. Ulangi perintahnya.")
        else:
            self._execute(action, argument, now)

    def cancel(self, code: str, now: int) -> None:
        self._waiting.pop(code, None)
        self._say("Dibatalkan.")

    def _execute(self, action: str, argument: str, now: int) -> None:
        bot = self.bot
        if action == "lanjut":
            if bot.journal.get("halted") and bot.performance and bot.account:
                bot.performance.forgive(bot.account.equity)
                bot.journal.set("halted", False)
            bot.journal.set("paused", False)
            self._say("▶️ Bot lanjut mencari entry.")
        elif action == "tutup":
            active = [t.id for t in bot.journal.active()]
            if argument.isdigit():
                bot.request_close([i for i in active if i == int(argument)])
                self._say("⛔ Posisi sedang ditutup.")
            else:
                bot.journal.set("paused", True)
                bot.request_close(active)
                self._say(f"⛔ {len(active)} posisi sedang ditutup. Bot dijeda.")
