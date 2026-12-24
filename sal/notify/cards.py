"""Every sentence the bot says. Indonesian, short, numbers written the Indonesian way."""

from __future__ import annotations

import html
from collections.abc import Iterable
from dataclasses import dataclass

from sal.broker.base import Account, Position
from sal.core import clock
from sal.core.engines import ENGINE_NAMES, ENGINES, Outlook, entry_problem
from sal.core.risk import Limits
from sal.reports import Health, Period, Tally
from sal.runtime.journal import TradeRow

DAYS = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des")

REASONS = {
    "near-close": "kurang dari 30 menit ke jam tutup",
    "weekend": "libur akhir pekan",
    "between-sessions": "jeda antar sesi",
    "busy": "mesin masih punya posisi",
    "paused": "bot dijeda",
    "drawdown": "rem drawdown aktif",
    "daily-loss": "batas rugi harian tercapai",
    "max-positions": "jumlah posisi sudah maksimal",
    "open-risk": "total risiko terbuka sudah penuh",
    "spread": "spread terlalu lebar",
    "min-lot": "lot minimum kebesaran untuk modal ini",
    "no-budget": "saldo kosong",
    "stale-quote": "harga broker tidak bergerak",
    "late": "bot sedang mati atau putus",
    "algo-off": "Algo Trading di MT5 mati",
    "not-armed": "uang asli belum diizinkan",
    "duplicate": "order ini sudah pernah dikirim",
    "rejected": "ditolak broker",
    "stop-too-close": "SL terlalu dekat menurut broker",
    "not-tradable": "simbol tidak bisa ditradingkan",
    "error": "terjadi error, lihat log",
}
EXITS = {
    "stop": "kena SL",
    "time": "jam tutup sesi",
    "target": "kena TP",
    "stop-out": "margin habis",
    "manual": "ditutup dari luar bot",
    "command": "perintah tutup",
    "no-stop": "SL tidak bisa dipasang",
}

KEYBOARD = [
    ["📊 Status", "📌 Posisi"],
    ["💰 Profit Harian", "🧾 Laporan Terakhir"],
    ["🔎 Kenapa Belum Entry?", "📈 Kinerja"],
    ["🧯 Log Error", "📁 Kirim CSV"],
    ["⏸ Jeda", "▶️ Lanjut", "⛔ Tutup Semua"],
]
LABELS = {
    "📊 Status": "status",
    "📌 Posisi": "posisi",
    "💰 Profit Harian": "profit",
    "🧾 Laporan Terakhir": "laporan",
    "🔎 Kenapa Belum Entry?": "sinyal",
    "📈 Kinerja": "kinerja",
    "🧯 Log Error": "log",
    "📁 Kirim CSV": "csv",
    "⏸ Jeda": "jeda",
    "▶️ Lanjut": "lanjut",
    "⛔ Tutup Semua": "tutup",
}
HELP = """🤖 <b>Perintah</b>
/status saldo, drawdown, keadaan bot
/posisi posisi terbuka, dengan tombol tutup
/profit profit 7 hari terakhir
/laporan laporan hari trading terakhir
/kinerja minggu ini dan bulan ini
/sinyal kenapa belum entry
/log error terakhir
/bersihkan arsipkan log error
/csv kirim semua catatan untuk Excel
/jeda berhenti buka posisi baru
/lanjut mulai lagi
/tutup tutup semua posisi dan jeda"""


# --- numbers and dates


def num(value: float, digits: int = 2) -> str:
    text = f"{value:,.{digits}f}".translate(str.maketrans(",.", ".,"))
    return text[1:] if text.startswith("-") and not text.strip("-0.,") else text  # no "-0,00"


def signed(value: float, digits: int = 2) -> str:
    text = num(value, digits)
    return text if text.startswith("-") or not text.strip("0.,") else f"+{text}"


def percent(value: float, digits: int = 2) -> str:
    return f"{num(value * 100, digits)}%"


def signed_percent(value: float, digits: int = 2) -> str:
    return f"{signed(value * 100, digits)}%"


def hm(ts: int) -> str:
    return f"{clock.jakarta(ts):%H.%M}"


def day_text(day: int, short: bool = False) -> str:
    date = clock.day_label(day)
    name = DAYS[date.weekday()]
    return f"{name[:3] if short else name} {date.day} {MONTHS[date.month - 1]}"


def when(ts: int) -> str:
    """'Rab 23 Des 21.30'"""
    local = clock.jakarta(ts)
    return f"{DAYS[local.weekday()][:3]} {local.day} {MONTHS[local.month - 1]} {hm(ts)}"


def duration(seconds: int) -> str:
    minutes = max(0, seconds) // 60
    hours, minutes = divmod(minutes, 60)
    if hours and minutes:
        return f"{hours} jam {minutes} menit"
    return f"{hours} jam" if hours else f"{minutes} menit"


def side_name(side: int) -> str:
    return "beli" if side > 0 else "jual"


def reasons(counts: dict[str, int]) -> str:
    return ", ".join(f"{REASONS.get(name, name)} {count}" for name, count in counts.items())


@dataclass(frozen=True)
class Cards:
    label: str  # DEMO or LIVE
    currency: str = "USC"
    idr_rate: float = 165.0
    digits: int = 2

    def money(self, value: float, sign: bool = False) -> str:
        return f"{signed(value) if sign else num(value)} {self.currency}"

    def rupiah(self, value: float) -> str:
        amount = num(abs(value) * self.idr_rate, 0)
        return f"{'-' if value < 0 and amount != '0' else ''}Rp{amount}"

    def price(self, value: float) -> str:
        return num(value, self.digits)

    # --- trades

    def opened(self, t: TradeRow, detail: dict, equity: float) -> str:
        icon = "🟢" if t.side > 0 else "🔴"
        return "\n".join(
            [
                f"{icon} <b>{side_name(t.side).upper()} {t.symbol}</b> · {t.engine} {ENGINE_NAMES[t.engine]}",
                f"Masuk {self.price(t.entry_price)} · SL {self.price(t.stop)}"
                f" ({percent(abs(t.entry_price - t.stop) / t.entry_price)})",
                f"Lot {num(t.lots)} · risiko {self.money(t.risk)} ({percent(t.risk / equity)}) ≈ {self.rupiah(t.risk)}",
                self.why(t.trigger, t.side, detail),
                f"Ditutup otomatis {when(t.flat_at)} WIB kalau SL tidak kena",
            ]
        )

    def why(self, trigger: str, side: int, detail: dict) -> str:
        if trigger == "opening-range":
            edge = "atas" if side > 0 else "bawah"
            return f"Tembus {edge} range pembukaan {self.price(detail['bottom'])} - {self.price(detail['top'])}"
        if trigger == "session-move":
            return (
                f"Bergerak {signed(detail['move_pct'] * side)}% sejak 09.30 New York, "
                f"biasanya {num(detail['usual_pct'])}%"
            )
        if trigger == "level-break":
            return f"Tembus {'resistance' if side > 0 else 'support'} {self.price(detail['level'])}"
        if trigger == "ema-cross":
            return f"EMA9 memotong EMA21 ke {'atas' if side > 0 else 'bawah'}"
        return "Posisi ini ditemukan di broker, bukan dari jurnal bot"

    def closed(self, t: TradeRow, today: Tally) -> str:
        icon = "✅" if t.profit > 0 else "❌"
        lines = [
            f"{icon} <b>{t.symbol} {signed(t.r)}R</b> · {t.engine} {ENGINE_NAMES[t.engine]}",
            f"{self.money(t.profit, sign=True)} ≈ {self.rupiah(t.profit)}",
            f"{side_name(t.side).capitalize()} {self.price(t.entry_price)} → {self.price(t.exit_price)}"
            f" · {duration(t.exit_time - t.entry_time)}",
            f"Tutup karena {EXITS.get(t.exit_reason, t.exit_reason)}",
            f"Terbaik {signed(max(t.best_r, t.r), 1)}R, terburuk {signed(min(t.worst_r, t.r), 1)}R",
            f"Hari ini {self.tally(today)}",
        ]
        return "\n".join(lines)

    def tally(self, x: Tally) -> str:
        if not x.trades:
            return "belum ada trade yang selesai"
        return f"{x.trades} trade, {x.wins} menang, {signed(x.r)}R, {self.money(x.profit, sign=True)}"

    # --- answers to commands

    def status(
        self,
        account: Account | None,
        state: str,
        day_change: float,
        drawdown: float,
        limits: Limits,
        open_trades: int,
        open_risk: float,
        today: Tally,
        now: int,
    ) -> str:
        lines = [f"📊 <b>Status</b> · {self.label}", f"Bot: {state}"]
        if account:
            lines += [
                f"Saldo {self.money(account.balance)} · ekuitas {self.money(account.equity)}"
                f" ≈ {self.rupiah(account.equity)}",
                f"Hari ini {signed_percent(day_change)} · batas rugi -{percent(limits.daily_loss, 1)}",
                f"Drawdown {percent(drawdown, 1)} · rem di {percent(limits.max_drawdown, 0)}",
                f"Posisi {open_trades} · risiko terbuka {self.money(open_risk)}"
                f" ({percent(open_risk / account.equity) if account.equity > 0 else '-'})",
            ]
        lines += [f"Trade selesai hari ini: {self.tally(today)}", self.session_hours(now)]
        return "\n".join(lines)

    def session_hours(self, now: int) -> str:
        flat = clock.next_flat(now)
        day = clock.new_york(flat).day
        opening = clock.at_new_york(day, clock.SESSION_OPEN)
        return f"Sesi New York {hm(opening)} - {hm(flat)} WIB"

    def position(self, t: TradeRow, p: Position | None) -> str:
        lines = [
            f"📌 <b>{t.symbol} {side_name(t.side).upper()} {num(t.lots)}</b> · {t.engine} {ENGINE_NAMES[t.engine]}"
        ]
        if p and t.entry_price:
            r = (p.price - t.entry_price) * t.side / abs(t.entry_price - t.stop)
            lines.append(
                f"{self.price(t.entry_price)} → {self.price(p.price)} · {signed(r)}R"
                f" · {self.money(p.profit, sign=True)} ≈ {self.rupiah(p.profit)}"
            )
        else:
            lines.append("Menunggu kabar dari broker")
        lines.append(f"SL {self.price(p.stop if p and p.stop else t.stop)} · tutup {when(t.flat_at)} WIB")
        return "\n".join(lines)

    def profit_table(self, rows: list[tuple[int, Tally]], title: str) -> str:
        total = Tally(
            sum(x.trades for _, x in rows),
            sum(x.wins for _, x in rows),
            sum(x.r for _, x in rows),
            sum(x.profit for _, x in rows),
        )
        lines = [f"{'Hari':<11}{'Trade':>5}{'R':>8}{self.currency:>10}"]
        for day, x in rows:
            result = f"{signed(x.r):>8}{signed(x.profit):>10}" if x.trades else f"{'-':>8}{'-':>10}"
            lines.append(f"{day_text(day, short=True):<11}{x.trades:>5}{result}")
        lines.append(f"{'Total':<11}{total.trades:>5}{signed(total.r):>8}{signed(total.profit):>10}")
        return f"💰 <b>{title}</b> · {self.label}\n<pre>" + "\n".join(lines) + f"</pre>\n≈ {self.rupiah(total.profit)}"

    def report(self, x: Period, title: str, errors: int | None = None) -> str:
        lines = [f"🧾 <b>{title}</b> · {self.label}"]
        if x.total.trades:
            change = f" ({signed_percent(x.value_change)})" if x.value_change is not None else ""
            lines += [
                f"Hasil {self.money(x.total.profit, sign=True)} ≈ {self.rupiah(x.total.profit)}{change}",
                f"{x.total.trades} trade, {x.total.wins} menang, {signed(x.total.r)}R",
            ]
        else:
            lines.append("Tidak ada trade yang selesai")
        if x.equity_end is not None:
            lines.append(f"Ekuitas {self.money(x.equity_end)} · drawdown terdalam {percent(x.max_drawdown, 1)}")
        keys = sorted({*x.engines, *x.paper})
        if keys:
            table = [f"{'':<9}{'nyata':>12}{'hitungan':>13}"]
            for symbol, engine in keys:
                real, paper = x.engines.get((symbol, engine)), x.paper.get((symbol, engine))
                left = f"{real.trades}x {signed(real.r)}R" if real else "-"
                right = f"{paper[0]}x {signed(paper[1])}R" if paper else "-"
                table.append(f"{symbol[:6]} {engine} {left:>12}{right:>13}")
            lines.append("\n<pre>" + "\n".join(table) + "</pre>")
            lines.append("Hitungan = hasil kalau semua sinyal diambil persis menurut aturan.")
        lines.append(f"Sinyal {x.signals}, masuk {x.entered}")
        if x.not_entered:
            lines.append(f"Tidak masuk: {reasons(x.not_entered)}")
        if x.matched or x.missing or x.extra:
            total = x.matched + x.missing + x.extra
            verdict = "✓" if not (x.missing or x.extra) else "⚠️ lihat log"
            lines.append(f"Sinyal bot cocok dengan hitung ulang: {x.matched} dari {total} {verdict}")
        if x.slippage:
            lines.append(f"Slip saat masuk rata-rata {num(sum(x.slippage) / len(x.slippage), 3)}R")
        if x.gaps:
            lines.append(f"Nyata dibanding hitungan {signed(sum(x.gaps) / len(x.gaps), 3)}R per trade")
        if errors is not None:
            lines.append(f"Catatan error: {errors or 'tidak ada'}")
        return "\n".join(lines)

    def health(self, periods: list[Health]) -> str:
        """The rule for stopping, docs/PLAN.md section 10."""
        if not periods:
            return "🩺 Batas wajar mulai dinilai setelah bot jalan 4 minggu."
        words = {"ok": "wajar", "check": "⚠️ periksa", "stop": "🚨 berhenti"}
        lines = ["🩺 <b>Masih wajar?</b> Mesin A dan B di BTC"]
        lines += [f"{x.weeks} minggu: {signed(x.r, 1)}R dari {x.trades} trade, {words[x.state]}" for x in periods]
        states = {x.state for x in periods}
        if "stop" in states:
            lines.append("Hasil ini hampir tidak mungkin cuma sial. Jeda bot, cari penyebabnya, mulai lagi dari demo.")
        elif "check" in states:
            lines.append("Periksa slip, spread, sinyal yang terlewat, dan log.")
        return "\n".join(lines)

    # --- why is there no entry?

    def waiting_for(self, engine: str, o: Outlook, now: int, holding: bool) -> str:
        """One line per engine about what has to happen before it enters."""
        name = f"{engine} {ENGINE_NAMES[engine]}: "
        if holding:
            return name + "sedang punya posisi"
        local = clock.new_york(now)
        if engine == "A":
            return name + self._waiting_a(o, now, local)
        problem = entry_problem(engine, now)
        if problem == "weekend" or (problem and local.weekday >= 4 and local.minute >= clock.ENTRY_PAUSE):
            return name + "libur akhir pekan, mulai lagi Senin pagi"
        if problem:
            return name + f"jeda sampai {hm(clock.at_new_york(local.day, clock.ENTRY_RESUME))} WIB"
        if engine == "B":
            edges = []
            if o.resistance:
                edges.append(f"di atas {self.price(o.resistance)}")
            if o.support:
                edges.append(f"di bawah {self.price(o.support)}")
            return name + (f"tunggu M15 tutup {' atau '.join(edges)}" if edges else "belum ada level yang dekat")
        now_above = o.fast > o.slow
        return name + f"tunggu EMA9 memotong EMA21 ke {'bawah' if now_above else 'atas'}"

    def _waiting_a(self, o: Outlook, now: int, local: clock.LocalTime) -> str:
        if local.weekday >= 5:
            return "libur akhir pekan"
        if local.minute < clock.SESSION_OPEN:
            return f"mulai {hm(clock.at_new_york(local.day, clock.SESSION_OPEN))} WIB"
        if local.minute >= clock.MOVE_END:
            return "selesai untuk hari ini"
        waits = []
        if local.minute < clock.RANGE_END + 15 and o.range_top is None:
            waits.append(f"mengukur range pembukaan sampai {hm(clock.at_new_york(local.day, clock.RANGE_END))} WIB")
        elif o.range_top is not None and not o.range_done and local.minute < clock.RANGE_ENTRY_END:
            waits.append(
                f"tunggu M15 tutup di atas {self.price(o.range_top)} atau di bawah {self.price(o.range_bottom)}"
            )
        if not o.move_done and o.next_check and o.usual_move is not None and o.session_open:
            move = o.close / o.session_open - 1
            waits.append(
                f"cek momentum {hm(clock.at_new_york(local.day, o.next_check))} WIB, "
                f"butuh gerak {percent(o.usual_move)}, sekarang {signed_percent(move)}"
            )
        return "; ".join(waits) or "kedua pemicu hari ini sudah terpakai"

    def signals_today(self, signals: Iterable[dict]) -> str:
        lines = []
        for s in signals:
            result = {"entered": "masuk", "shadow": "dicatat saja (shadow)", "new": "diproses"}.get(
                s["decision"], f"tidak, {REASONS.get(s['reason'], s['reason'])}"
            )
            lines.append(f"{hm(s['time'])} {s['symbol'][:3]} {s['engine']} {side_name(s['side'])}: {result}")
        return "\n".join(lines[-20:]) or "belum ada"

    # --- problems

    def error(self, part: str, text: str) -> str:
        return f"⚠️ <b>Error di bagian {html.escape(part)}</b>\n{html.escape(text[:600])}\nDetail lengkap: /log"

    def log(self, entries: list[str]) -> str:
        if not entries:
            return "🧯 Tidak ada error tercatat."
        body = "\n\n".join(html.escape(_shorten(entry)) for entry in entries)
        return f"🧯 <b>{len(entries)} catatan terakhir</b>\n<pre>{body}</pre>"


def _shorten(entry: str, limit: int = 700) -> str:
    """First line and the end of a traceback say the most."""
    if len(entry) <= limit:
        return entry
    first, *rest = entry.split("\n")
    return f"{first[:300]}\n...\n" + "\n".join(rest)[-(limit - min(len(first), 300)) :]


def engine_modes(modes: dict[str, str]) -> str:
    words = {"trade": "order", "shadow": "catat saja", "off": "mati"}
    return ", ".join(f"{e} {words[modes[e]]}" for e in ENGINES if e in modes)
