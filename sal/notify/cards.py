"""Every sentence the bot says. Indonesian, short, numbers written the Indonesian way."""

from __future__ import annotations

import html
from collections.abc import Iterable
from dataclasses import dataclass

from sal.broker.base import Account, Position, Quote
from sal.core import clock
from sal.core.engines import ENGINE_NAMES, ENGINES, Outlook, Signal, entry_problem
from sal.core.risk import Limits
from sal.reports import Health, Period, Tally, bad_days, stop_slippage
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
    "ai-no": "ditolak AI",
    "ai-off": "AI tidak menjawab",
    "ai-budget": "batas biaya AI hari ini habis",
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
    ["📊 Status Akun", "🔍 Scan Pasar"],
    ["📋 Posisi Aktif", "🎯 Matriks Multi-TF"],
    ["💰 Rekap Hari Ini", "📈 Audit CSV"],
    ["🔄 Reset Risk", "⚠️ Log Error"],
    ["🟢 Buka Kunci", "🛑 Kunci Darurat"],
    ["🔎 Cek Kenapa Ga Entry", "🧹 Bersihkan Log"],
    ["🧠 Cek Posisi", "💵 Daily Profit"],
    ["📑 Laporan Hari Ini", "🏆 Kinerja"],
]
LABELS = {
    "📊 Status Akun": "status",
    "🔍 Scan Pasar": "scan",
    "📋 Posisi Aktif": "positions",
    "🎯 Matriks Multi-TF": "matrix",
    "💰 Rekap Hari Ini": "recap",
    "📈 Audit CSV": "audit",
    "🔄 Reset Risk": "reset",
    "⚠️ Log Error": "error",
    "🟢 Buka Kunci": "resume",
    "🛑 Kunci Darurat": "stop",
    "🔎 Cek Kenapa Ga Entry": "check",
    "🧹 Bersihkan Log": "clear_error",
    "🧠 Cek Posisi": "review",
    "💵 Daily Profit": "daily_profit",
    "📑 Laporan Hari Ini": "report",
    "🏆 Kinerja": "kinerja",
}
MENU = {  # also shown by Telegram when the owner types "/"
    "status": "Cek saldo, ekuitas, dan sisa kuota risiko",
    "check": "Kenapa belum entry, dan harga yang ditunggu",
    "scan": "Pindai pasar sekarang (tanpa membuka order)",
    "matrix": "Arah tren M15, H1, dan H4",
    "recap": "Rekap dan profit factor hari ini",
    "positions": "Posisi terbuka dan tombol tutup",
    "review": "Periksa posisi terbuka satu per satu",
    "daily_profit": "Profit 7 hari terakhir",
    "report": "Laporan hari ini + file CSV",
    "kinerja": "Minggu ini dan bulan ini",
    "audit": "Unduh semua catatan (CSV)",
    "error": "Cek log error",
    "clear_error": "Bersihkan log error (diarsipkan)",
    "stop": "Kunci darurat: tutup semua posisi + kunci entry",
    "jeda": "Kunci entry saja, posisi tetap dijaga",
    "resume": "Buka kunci, rugi harian tetap dihitung",
    "reset": "Reset penuh rem risiko, dengan konfirmasi",
}
HELP = "📖 <b>PANDUAN PERINTAH SAL-TRADING</b>\n\n" + "\n".join(f"/{name}: {text}" for name, text in MENU.items())
LINE = "━" * 20


# --- the server, see sal/server_check.py

SERVER_SILENCE = 3600  # seconds. It should have looked six times by then


def server_hello(label: str, checks: int) -> str:
    return (
        f"🩺 <b>Pantauan server aktif</b> · {label}\n"
        f"Mulai sekarang server memeriksa {checks} hal sendiri, juga kalau bot macet atau komputer kamu mati. "
        "Aku hanya bicara kalau ada yang rusak, dan sekali lagi kalau sudah beres."
    )


def server_news(label: str, broken: Iterable[str], fixed: Iterable[str]) -> str:
    lines = [f"🩺 <b>Pantauan server</b> · {label}"]
    lines += [f"⚠️ {html.escape(text)}" for text in broken]
    lines += [f"✅ Sudah beres: {html.escape(text)}" for text in fixed]
    return "\n".join(lines)


def server_line(state: dict | None, now: float) -> str:
    """For the evening message. The bot looks after the one that looks after the server."""
    if state is None:
        return ""
    if now - state["time"] > SERVER_SILENCE:
        return "⚠️ Pemeriksa server berhenti. Cek timer sal-server-check di VPS."
    problems = [problem["text"] for problem in state["problems"].values() if problem["told"]]
    return f"⚠️ Server: {html.escape('; '.join(problems))}" if problems else "Server: semua baik"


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


def frame(title: str, *blocks: Iterable[str]) -> str:
    """A title and blocks of lines, separated by rules."""
    body = [line for block in blocks if block for line in (LINE, *block)]
    return "\n".join([LINE, title, *body, LINE])


def row(name: str, value: str, extra: str = "", width: int = 11) -> str:
    return f"• <b>{name}</b>{' ' * (width - len(name))}: <code>{value}</code>{f' {extra}' if extra else ''}"


def way(side: int) -> str:
    return "🔵 <b>BUY/LONG</b>" if side > 0 else "🟡 <b>SELL/SHORT</b>"


def trend_name(trend: int) -> str:
    return {1: "BULLISH", -1: "BEARISH"}.get(trend, "NETRAL")


def trend_tag(trend: int) -> str:
    return {1: "🟢 BULL", -1: "🔴 BEAR"}.get(trend, "⚪ N/A")


def reasons(counts: dict[str, int]) -> str:
    return ", ".join(f"{REASONS.get(name, name)} {count}" for name, count in counts.items())


@dataclass(frozen=True)
class Cards:
    label: str  # DEMO, SIMULASI or LIVE
    currency: str = "USC"
    idr_rate: float = 165.0
    digits: int = 2

    def money(self, value: float, sign: bool = False) -> str:
        return f"{signed(value) if sign else num(value)} {self.currency}"

    def rupiah(self, value: float) -> str:
        amount = num(abs(value) * self.idr_rate, 0)
        return f"{'-' if value < 0 and amount != '0' else ''}Rp{amount}"

    @staticmethod
    def idr(value: float) -> str:
        """An amount that already is in rupiah."""
        return f"Rp{num(value, 0)}"

    def price(self, value: float) -> str:
        return num(value, self.digits)

    # --- trades

    def opened(
        self,
        t: TradeRow,
        signal: dict | None,
        account: Account,
        atr: float | None,
        room: float,
        verdict: dict | None = None,
    ) -> str:
        """`room` is what may still be lost today."""
        width = abs(t.entry_price - t.stop)
        why = [f"📡 <b>ANALISA SINYAL</b> · {self.label}", row("Mesin", f"{t.engine} {ENGINE_NAMES[t.engine]}")]
        if signal:
            why.append(row("Tren H1", trend_name(signal["trend"])))
        if atr:
            why.append(row("SL ATR", num(width / atr, 1)))
        why.append(f"• <b>Alasan</b>     : {self.why(t.trigger, t.side, signal['detail'] if signal else {})}")
        if verdict and verdict["approve"]:
            said = html.escape(verdict["reason"])
            why.append(f"• <b>AI</b>         : ✅ setuju <code>{num(verdict['confidence'], 0)}%</code> {said}")
        elif verdict:
            why.append("• <b>AI</b>         : ⚪ tidak menjawab, jalan menurut aturan")
        deal = [
            row("Pair", t.symbol),
            f"• <b>Side</b>       : {way(t.side)}",
            row("Qty", f"{num(t.lots)} Lot"),
            row("Entry", self.price(t.entry_price)),
            row("SL", self.price(t.stop), f"(~{self.money(t.risk)} / {self.rupiah(t.risk)})"),
            row("TP", "tanpa TP", f"(ditutup otomatis {when(t.flat_at)} WIB)"),
            row("Risk", percent(t.risk / account.equity) if account.equity > 0 else "-"),
            row("Ticket", f"#{t.ticket}"),
            row("Saldo", self.money(account.balance)),
            row("Sisa Kuota", self.money(room), "rugi hari ini"),
        ]
        return "\n".join([LINE, *why, LINE, "🚀 <b>OPEN POSITION</b>", LINE, *deal, LINE])

    def ai_verdict(self, s: Signal, approve: bool | None, reason: str, blocked: bool) -> str:
        """Sent when the AI said no, or said nothing."""
        lines = [
            row("Sinyal", s.symbol, f"({'BUY' if s.side > 0 else 'SELL'}) {s.engine} {ENGINE_NAMES[s.engine]}"),
            row("Harga", self.price(s.price)),
            f"• <b>Alasan</b>     : {html.escape(reason) or '-'}",
            f"• <b>Akibat</b>     : {'sinyal dilewati, tidak ada order' if blocked else 'jalan menurut aturan'}",
        ]
        title = "🤖 <b>AI MENOLAK SINYAL</b>" if approve is False else "🤖 <b>AI TIDAK MENJAWAB</b>"
        return frame(f"{title} · {self.label}", lines)

    def ai_score(self, verdicts: list[dict]) -> str:
        """Did listening to the AI pay? Every signal counts with the result it had according to the rules."""

        def part(rows: list[dict]) -> str:
            known = [v["r"] for v in rows if v["r"] is not None]
            return f"{len(rows)} ({signed(sum(known))}R)" if known else str(len(rows))

        yes, no = ([v for v in verdicts if v["approve"] == answer] for answer in (1, 0))
        text = f"🤖 AI setuju {part(yes)}, tolak {part(no)}"
        silent = len(verdicts) - len(yes) - len(no)
        return text + (f", tidak menjawab {silent}" if silent else "") + f", biaya {self.idr(_cost(verdicts))}"

    def milestone(self, t: TradeRow, p: Position, r: float) -> str:
        return frame(
            "📈 <b>POSISI BERJALAN</b>",
            [
                row("Simbol", t.symbol, f"({'BUY' if t.side > 0 else 'SELL'}) {t.engine} {ENGINE_NAMES[t.engine]}"),
                row("Profit Live", f"{signed(r)}R", f"≈ {self.money(p.profit, sign=True)} / {self.rupiah(p.profit)}"),
                row("Harga", f"{self.price(t.entry_price)} → {self.price(p.price)}"),
                row("SL", self.price(p.stop or t.stop), "tetap di tempat"),
                row("Tutup", f"{when(t.flat_at)} WIB"),
            ],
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
        won, best, worst = t.profit > 0, max(t.best_r, t.r), min(t.worst_r, t.r)
        slip = stop_slippage(t) or 0.0
        title = {"stop": "STOP LOSS KENA", "time": "JAM TUTUP SESI", "command": "DITUTUP LEWAT PERINTAH"}.get(
            t.exit_reason, "DITUTUP"
        )
        lines = [
            row("Simbol", t.symbol, f"({'BUY' if t.side > 0 else 'SELL'})", 14),
            row("Mesin", f"{t.engine} {ENGINE_NAMES[t.engine]}", width=14),
            row("Volume", f"{num(t.lots)} Lot", width=14),
            f"• <b>Hasil Akhir</b>   : {'🟢 PROFIT' if won else '🔴 RUGI'} "
            f"(<code>{self.money(t.profit, sign=True)}</code> / {self.rupiah(t.profit)})",
            row("Capaian R", f"{signed(t.r)}R", width=14),
            row("Puncak (MFE)", f"{signed(best)}R", width=14),
            row("Terburuk (MAE)", f"{signed(worst)}R", width=14),
        ]
        if won and best > 0:
            lines.append(row("Efisiensi Exit", percent(t.r / best, 0), f"(sisa {signed(best - t.r)}R di meja)", 14))
        elif not won:
            lines.append(f"• <b>Diagnosa</b>      : {self.diagnosis(t.exit_time - t.entry_time, best)}")
        lines += [
            row("Durasi", duration(t.exit_time - t.entry_time), width=14),
            row("Harga Masuk", self.price(t.entry_price), width=14),
            row("Harga Keluar", self.price(t.exit_price), width=14),
            *([row("Selip SL", f"{num(slip)}R", "terisi lebih jelek dari harga SL", 14)] if slip >= 0.01 else []),
            row("Tiket", f"#{t.ticket}", width=14),
            f"• <b>Keterangan</b>    : Tutup karena {EXITS.get(t.exit_reason, t.exit_reason)}",
        ]
        icon = "🎯" if won else "🛑"
        heading = f"{icon} <b>TRANSAKSI SELESAI: {title}</b> · {self.label}"
        return frame(heading, lines, [f"📅 Hari ini: {self.tally(today)}"])

    def skipped(self, left_out: list[tuple[Signal, str]]) -> str:
        lines = [f"⏭️ <b>Sinyal tidak jadi entry</b> · {self.label}"]
        for s, reason in left_out:
            what = f"{s.symbol} {s.engine} {side_name(s.side)} {hm(s.time)}"
            lines.append(f"• {what} di sekitar {self.price(s.price)}: {REASONS.get(reason, reason)}")
        return "\n".join(lines)

    def trade_line(self, t: TradeRow, p: Position | None = None) -> str:
        """One trade in one line, for lists."""
        if t.entry_price is None:
            return f"• <b>{t.engine} {side_name(t.side)}</b> {hm(t.created_at)}: menunggu kabar dari broker"
        start = f"• <b>{t.engine} {side_name(t.side)}</b> {hm(t.entry_time)}"
        if t.status != "closed":
            return f"{start}: masih terbuka" + (f", {self.money(p.profit, sign=True)}" if p else "")
        notes = [EXITS.get(t.exit_reason, t.exit_reason)]
        if t.profit <= 0 and t.best_r >= 0.3:
            notes.append(f"sempat {signed(t.best_r)}R")
        if (slip := stop_slippage(t) or 0.0) >= 0.01:
            notes.append(f"selip SL {num(slip)}R")
        result = f"{signed(t.r)}R, {self.money(t.profit, sign=True)}"
        return f"{start}–{hm(t.exit_time)}: {result} ({', '.join(notes)})"

    def evening(
        self,
        state: str,
        trades: list[tuple[TradeRow, Position | None]],
        left_out: dict[str, int],
        waits: list[str],
        room: float,
        server: str,
    ) -> str:
        """The message of every weekday night. It also answers why there is no trade yet."""
        lines = [f"🌙 <b>Kabar malam</b> · {self.label}", LINE, f"Bot: {state}"]
        lines += [self.trade_line(t, p) for t, p in trades] or ["Belum ada entry hari ini."]
        if left_out:
            lines.append(f"Sinyal yang tidak jadi: {reasons(left_out)}")
        if waits:
            lines += ["", "⏳ <b>Yang ditunggu</b>", *(f"• {text}" for text in waits)]
        lines += ["", f"Sisa batas rugi hari ini {self.money(room)} ≈ {self.rupiah(room)}"]
        return "\n".join([*lines, *([server] if server else []), LINE])

    def diagnosis(self, held: int, best: float) -> str:
        if best >= 0.3:
            return f"sempat untung {signed(best)}R lalu berbalik"
        if held < 10 * clock.MINUTE:
            return "SL kena kurang dari 10 menit setelah masuk"
        return "tidak pernah untung berarti, arahnya salah"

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
        ai: tuple[float, float] | None = None,
    ) -> str:
        """`ai` is what the AI cost today and what it may cost, in rupiah."""
        rows = [f"• <b>Bot</b>        : {state}"]
        if account:
            room = max(0.0, limits.daily_loss + day_change) * account.equity
            share = percent(open_risk / account.equity) if account.equity > 0 else "-"
            rows += [
                row("Saldo", self.money(account.balance)),
                row("Ekuitas", self.money(account.equity), f"≈ {self.rupiah(account.equity)}"),
                row("Hari ini", signed_percent(day_change), f"(batas rugi -{percent(limits.daily_loss, 1)})"),
                row("Sisa Kuota", self.money(room), f"≈ {self.rupiah(room)}"),
                row("Drawdown", percent(drawdown, 1), f"(rem di {percent(limits.max_drawdown, 0)})"),
                row("Posisi", str(open_trades), f"risiko terbuka {self.money(open_risk)} ({share})"),
            ]
        if ai:
            rows.append(row("AI", "aktif", f"hari ini {self.idr(ai[0])} dari {self.idr(ai[1])}"))
        rows += [f"• <b>Selesai</b>    : {self.tally(today)}", f"• <b>Jadwal</b>     : {self.session_hours(now)}"]
        return frame(f"📊 <b>STATUS AKUN</b> · {self.label}", rows)

    def session_hours(self, now: int) -> str:
        flat = clock.next_flat(now)
        day = clock.new_york(flat).day
        opening = clock.at_new_york(day, clock.SESSION_OPEN)
        return f"Sesi New York {hm(opening)} - {hm(flat)} WIB"

    def position(self, t: TradeRow, p: Position | None) -> str:
        side = "BUY" if t.side > 0 else "SELL"
        lines = [f"📋 <b>{t.symbol} {side} {num(t.lots)}</b> · {t.engine} {ENGINE_NAMES[t.engine]}"]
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

    def review(self, t: TradeRow, p: Position, o: Outlook | None, now: int) -> str:
        """The facts about one open position. The rules decide when it closes, not this text."""
        r = (p.price - t.entry_price) * t.side / abs(t.entry_price - t.stop)
        icon = "🟢" if r >= 0 else "🔴"
        lines = [
            row("Posisi", f"{t.symbol} {'BUY' if t.side > 0 else 'SELL'} {num(t.lots)}", f"{t.engine} #{t.ticket}"),
            row("Floating", f"{signed(r)}R", f"{icon} {self.money(p.profit, sign=True)} / {self.rupiah(p.profit)}"),
            row("Rentang", f"{signed(min(t.worst_r, r))}R sampai {signed(max(t.best_r, r))}R"),
            row("Umur", duration(now - t.entry_time), f"sisa {duration(t.flat_at - now)}"),
            row("Jarak SL", percent(abs(p.price - (p.stop or t.stop)) / p.price), f"di {self.price(p.stop or t.stop)}"),
        ]
        if o:
            agrees = {t.side: "searah posisi", -t.side: "melawan posisi"}.get(o.trend, "belum jelas")
            lines.append(row("Tren H1", trend_name(o.trend), agrees))
        lines.append(f"• <b>Aturan</b>     : tahan sampai SL atau {when(t.flat_at)} WIB")
        return "\n".join(lines)

    def scan(self, symbol: str, o: Outlook, q: Quote | None, waits: list[str]) -> list[str]:
        price = q.bid if q else o.close
        lines = [f"<b>{symbol}</b> <code>{self.price(price)}</code> · H1 {trend_tag(o.trend)}"]
        if q:
            cost = f" ({percent(q.spread / o.atr_m15, 0)} dari ATR)" if o.atr_m15 else ""
            lines.append(f"  ├ Spread {self.price(q.spread)}{cost} · ATR M15 {self.price(o.atr_m15)}")
        edges = [
            f"{name} {self.price(level)} ({signed_percent(level / price - 1)})"
            for name, level in (("R", o.resistance), ("S", o.support))
            if level
        ]
        if edges:
            lines.append("  ├ SNR tembus: " + " · ".join(edges))
        marks = ["├"] * (len(waits) - 1) + ["└"]
        return lines + [f"  {mark} {text}" for mark, text in zip(marks, waits, strict=True)]

    def matrix(self, rows: dict[str, list[tuple[str, int, float]] | None]) -> str:
        """symbol -> (time frame, trend, distance between the averages in ATR)"""
        lines = []
        for symbol, frames in rows.items():
            if not frames:
                lines.append(f"• <b>{symbol}</b>: ⚠️ data belum tersedia")
                continue
            total = sum(trend for _, trend, _ in frames)
            verdict = (
                "🟢 SEARAH NAIK"
                if total == len(frames)
                else "🔴 SEARAH TURUN"
                if total == -len(frames)
                else "🟡 CAMPUR"
            )
            lines.append(f"• <b>{symbol}</b>: {verdict}")
            marks = ["├"] * (len(frames) - 1) + ["└"]
            for mark, (name, trend, strength) in zip(marks, frames, strict=True):
                lines.append(f"  {mark} <code>{name:<3}</code> {trend_tag(trend)} · kekuatan {num(strength)}")
        note = [
            "ℹ️ Untuk dibaca saja. EMA20 dibanding EMA50, kekuatan = jaraknya dalam ATR.",
            "Entry ditentukan mesin A, B, dan C, bukan matriks ini.",
        ]
        return frame("🎯 <b>MATRIKS MULTI-TF (M15 / H1 / H4)</b>", lines, note)

    def recap(self, x: Period, opened: int, floating: float, room: float, limits: Limits) -> str:
        profits = [t.profit or 0.0 for t in x.trades]
        gain, loss = sum(p for p in profits if p > 0), -sum(p for p in profits if p < 0)
        factor = num(gain / loss) if loss else "∞" if gain else "-"
        rate = percent(x.total.wins / x.total.trades, 0) if x.total.trades else "-"
        icon = "🟢" if x.total.profit > 0 else "🔴" if x.total.profit < 0 else "⚪"
        return frame(
            f"💰 <b>REKAP KINERJA HARI INI</b> · {self.label}",
            [
                row("Sinyal", str(x.signals), f"masuk {x.entered}", 14),
                row("Posisi baru", str(opened), width=14),
                row("Posisi selesai", str(x.total.trades), width=14),
                row("Tingkat Menang", rate, f"({x.total.wins}W / {x.total.trades - x.total.wins}L)", 14),
                row("Hasil bersih", self.money(x.total.profit, sign=True), f"{icon} {self.rupiah(x.total.profit)}", 14),
                row("Total R", f"{signed(x.total.r)}R", width=14),
                row("Floating", self.money(floating, sign=True), width=14),
                row("Gross Profit", self.money(gain, sign=True), width=14),
                row("Gross Loss", self.money(-loss, sign=True), width=14),
                row("Profit Factor", factor, width=14),
            ],
            [
                "🛡️ <b>KAPASITAS RISIKO</b>",
                row("Batas harian", percent(limits.daily_loss, 1), "dari ekuitas", 14),
                row("Sisa Kuota", self.money(room), f"≈ {self.rupiah(room)}", 14),
            ],
        )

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
        lines = [f"🧾 <b>{title}</b> · {self.label}", LINE]
        if x.total.trades:
            change = f" ({signed_percent(x.total.profit / x.equity_start)})" if x.equity_start else ""
            lines += [
                f"Hasil {self.money(x.total.profit, sign=True)} ≈ {self.rupiah(x.total.profit)}{change}",
                f"{x.total.trades} trade, {x.total.wins} menang, {signed(x.total.r)}R",
            ]
        else:
            lines.append("Tidak ada trade yang selesai")
        if x.equity_end is not None:
            lines.append(f"Ekuitas {self.money(x.equity_end)} · drawdown terdalam {percent(x.max_drawdown, 1)}")
        if x.first_day == x.last_day and x.trades:
            lines += ["", *(self.trade_line(t) for t in x.trades)]
            often = bad_days(x.trades)
            if often:
                count = f"{num(often, 0)} kali sebulan" if often >= 1 else f"{num(often * 12, 0)} kali setahun"
                lines.append(f"Hari seburuk ini muncul sekitar {count} di data 2018-2026.")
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
        if x.verdicts:
            lines.append(self.ai_score(x.verdicts))
        if x.matched or x.missing or x.extra:
            total = x.matched + x.missing + x.extra
            verdict = "✓" if not (x.missing or x.extra) else "⚠️ lihat log"
            lines.append(f"Sinyal bot cocok dengan hitung ulang: {x.matched} dari {total} {verdict}")
        if x.slippage:
            lines.append(f"Slip saat masuk rata-rata {num(sum(x.slippage) / len(x.slippage), 3)}R")
        if x.stop_slips:
            average, worst = sum(x.stop_slips) / len(x.stop_slips), max(x.stop_slips)
            lines.append(f"Selip SL rata-rata {num(average, 3)}R, terburuk {num(worst, 3)}R")
        if x.gaps:
            lines.append(f"Nyata dibanding hitungan {signed(sum(x.gaps) / len(x.gaps), 3)}R per trade")
        if errors is not None:
            lines.append(f"Catatan error: {errors or 'tidak ada'}")
        return "\n".join([*lines, LINE])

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
        if engine == "D":
            return name + "tanpa uang, hasilnya dihitung tiap pagi"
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
        return f"⚠️ <b>Error di bagian {html.escape(part)}</b>\n{html.escape(text[:600])}\nDetail lengkap: /error"

    def log(self, entries: list[str]) -> str:
        if not entries:
            return "🧯 Tidak ada error tercatat."
        body = "\n\n".join(html.escape(_shorten(entry)) for entry in entries)
        return f"🧯 <b>{len(entries)} catatan terakhir</b>\n<pre>{body}</pre>"


def _cost(verdicts: list[dict]) -> float:
    return sum(v["cost"] for v in verdicts)


def _shorten(entry: str, limit: int = 700) -> str:
    """First line and the end of a traceback say the most."""
    if len(entry) <= limit:
        return entry
    first, *rest = entry.split("\n")
    return f"{first[:300]}\n...\n" + "\n".join(rest)[-(limit - min(len(first), 300)) :]


def engine_modes(modes: dict[str, str]) -> str:
    words = {"trade": "order", "shadow": "catat saja", "off": "mati"}
    return ", ".join(f"{e} {words[modes[e]]}" for e in ENGINES if e in modes)
