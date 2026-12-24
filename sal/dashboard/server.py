"""A read-only page about the running bot.

It opens the journal in read-only mode and has no buttons for the bot, so it cannot influence it.
It listens on this computer only. With a Door it asks for a password, so that a web server (nginx) may
pass visitors from outside on to it.
"""

from __future__ import annotations

import base64
import hashlib
import json
import time
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from sal import reports
from sal.config import Config
from sal.core import clock
from sal.core.engines import ENGINE_NAMES
from sal.dashboard.door import STAY, Door
from sal.notify.cards import EXITS, REASONS, day_text, when
from sal.runtime.journal import Journal, TradeRow
from sal.runtime.logs import last_errors

PAGE = Path(__file__).with_name("index.html")
LOGIN = Path(__file__).with_name("login.html")
COOKIE = "__Host-sal"
MAX_POINTS = 600
MAX_FORM = 1000  # bytes


def read_state(config: Config, now: int) -> dict:
    """Everything the page shows, as plain data."""
    journal = Journal(config.folder / "journal.sqlite", read_only=True)
    try:
        beat_file = config.folder / "heartbeat.json"
        beat = json.loads(beat_file.read_text(encoding="utf-8")) if beat_file.is_file() else {}
        today = clock.trading_day(now)
        first = clock.trading_day(journal.get("first_start", now))
        paper: dict[int, float] = {}
        for row in journal.paper(first, today):
            paper[row["day"]] = paper.get(row["day"], 0.0) + row["r"]
        curve = journal.equity()
        thin = max(1, len(curve) // MAX_POINTS)
        performance = journal.get("performance") or {}
        closed = journal.closed()
        floating = beat.get("floating") or {}
        fresh = clock.trading_day(beat.get("time", 0)) == today
        return {
            "label": config.label,
            "currency": beat.get("currency") or "USC",
            "idr_rate": config.idr_rate,
            "now": now,
            "beat": beat,
            "paused": bool(journal.get("paused")),
            "halted": bool(journal.get("halted")),
            "limits": {"daily_loss": config.limits.daily_loss, "max_drawdown": config.limits.max_drawdown},
            "drawdown": curve[-1]["drawdown"] if curve else 0,
            "day_change": beat["day_change"]
            if fresh and "day_change" in beat
            else (curve[-1]["value"] / performance["day_value"] - 1 if curve and performance else 0),
            "today": beat.get("today") if fresh else None,
            "total": _total(closed),
            "ai": _ai(config, journal, now),
            "waiting": beat.get("waiting") or {},
            "curve": [
                {"time": p["time"], "equity": p["equity"], "growth": p["value"] - 100, "drawdown": p["drawdown"]}
                for i, p in enumerate(curve)
                if i % thin == 0 or i == len(curve) - 1
            ],
            "days": [
                {"day": day, "name": day_text(day), "trades": x.trades, "r": x.r, "profit": x.profit}
                | {"paper": paper.get(day)}
                for day, x in reports.daily_rows(journal, first, today)
                if x.trades or day in paper or clock.day_label(day).weekday() < 5
            ],
            "open": [
                {
                    "symbol": t.symbol,
                    "engine": f"{t.engine} {ENGINE_NAMES[t.engine]}",
                    "side": "beli" if t.side > 0 else "jual",
                    "lots": t.lots,
                    "entry": t.entry_price,
                    "stop": t.stop,
                    "risk": t.risk,
                    "floating": floating.get(t.tag),
                    "closes": when(t.flat_at),
                }
                for t in journal.active()
            ],
            "trades": [
                {
                    "time": when(t.exit_time),
                    "symbol": t.symbol,
                    "engine": f"{t.engine} {ENGINE_NAMES[t.engine]}",
                    "side": "beli" if t.side > 0 else "jual",
                    "r": t.r,
                    "profit": t.profit,
                    "reason": EXITS.get(t.exit_reason, t.exit_reason),
                }
                for t in closed[-20:][::-1]
            ],
            "signals": [
                {
                    "time": when(s["time"]),
                    "symbol": s["symbol"],
                    "engine": f"{s['engine']} {ENGINE_NAMES[s['engine']]}",
                    "side": "beli" if s["side"] > 0 else "jual",
                    "result": {"entered": "masuk", "shadow": "dicatat saja"}.get(s["decision"])
                    or REASONS.get(s["reason"], s["reason"] or "diproses"),
                    "ai": _opinion(journal.verdict(s["id"])),
                }
                for s in journal.signals(now - 3 * clock.DAY, now)[-20:][::-1]
            ],
            "errors": [entry[:1500] for entry in last_errors(config.folder / "logs", 8)][::-1],
        }
    finally:
        journal.close()


def _total(closed: list[TradeRow]) -> dict:
    tally = reports.Tally.of(closed)
    profits = [t.profit or 0 for t in closed]
    lost = -sum(p for p in profits if p < 0)
    return {
        "trades": tally.trades,
        "wins": tally.wins,
        "profit": tally.profit,
        "r": tally.r,
        "factor": sum(p for p in profits if p > 0) / lost if lost else None,
    }


def _ai(config: Config, journal: Journal, now: int) -> dict | None:
    """The second opinions since the budget started again, at 00:00 UTC."""
    if not config.ai.enabled:
        return None
    today = now // clock.DAY
    answers = [v["approve"] for v in journal.verdicts(today * clock.DAY, now)]
    day, spent = journal.get("ai_spent", [None, 0.0])
    return {
        "yes": sum(a == 1 for a in answers),
        "no": sum(a == 0 for a in answers),
        "silent": sum(a is None for a in answers),
        "spent": spent if day == today else 0.0,
        "limit": config.ai.daily_limit_idr,
    }


def _opinion(verdict: dict | None) -> str:
    if verdict is None:
        return ""
    word = {1: "AI setuju", 0: "AI menolak"}.get(verdict["approve"], "AI tidak menjawab")
    return f"{word}: {verdict['reason']}" if verdict["reason"] else word


def make_server(config: Config, port: int, door: Door | None = None) -> ThreadingHTTPServer:
    script = PAGE.read_text(encoding="utf-8").partition("<script>")[2].partition("</script>")[0]
    allowed = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    policy = (
        f"default-src 'none'; script-src 'sha256-{allowed}'; style-src 'unsafe-inline'; img-src data:; "
        "connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
    )

    class Handler(BaseHTTPRequestHandler):
        timeout = 20  # a visitor that says nothing must not keep a thread

        def do_GET(self) -> None:
            if door is None and self._host() not in ("127.0.0.1", "localhost"):  # a website posing as this page
                self._answer(403, "text/plain", b"ditolak")
            elif door and self.path == "/masuk":
                self._login()
            elif door and not self._inside():
                if self.path == "/api/state":
                    self._answer(401, "application/json", b'{"problem": "Belum masuk"}')
                else:
                    self._move("/masuk")
            elif self.path == "/":
                self._answer(200, "text/html; charset=utf-8", PAGE.read_bytes())
            elif self.path == "/api/state":
                try:
                    state = read_state(config, int(time.time())) | {"login": door is not None}
                    body, status = json.dumps(state).encode(), 200
                except FileNotFoundError as error:
                    body, status = json.dumps({"problem": str(error)}).encode(), 503
                self._answer(status, "application/json", body)
            else:
                self._answer(404, "text/plain", b"tidak ada")

        def do_POST(self) -> None:
            """Only to log in and out. There is nothing about the bot that can be changed from here."""
            size = self.headers.get("Content-Length", "")
            if door is None or self.path not in ("/masuk", "/keluar"):
                self.close_connection = True
                self._answer(501, "text/plain", b"halaman ini hanya bisa dibaca")
            elif not (size.isascii() and size.isdigit() and int(size) <= MAX_FORM):
                self.close_connection = True
                self._answer(413, "text/plain", b"ditolak")
            else:
                form = parse_qs(self.rfile.read(int(size)).decode("utf-8", "replace"))
                if self.path == "/keluar":
                    self._move("/masuk", self._cookie("", 0))
                    return
                visitor = self.headers.get("X-Real-IP") or self.client_address[0]
                ticket = door.enter(visitor, form.get("sandi", [""])[0])
                if ticket:
                    self._move("/", self._cookie(ticket, STAY))
                elif seconds := door.wait(visitor):
                    self._login(429, f"Terlalu banyak salah. Coba lagi {(seconds + 59) // 60} menit lagi.")
                else:
                    self._login(403, "Sandi salah.")

        def _host(self) -> str:
            return self.headers.get("Host", "").rsplit(":", 1)[0]

        def _inside(self) -> bool:
            try:
                found = SimpleCookie(self.headers.get("Cookie", "")).get(COOKIE)
            except CookieError:
                return False
            return found is not None and door.knows(found.value)

        @staticmethod
        def _cookie(value: str, seconds: int) -> dict[str, str]:
            # Lax and not Strict, so that a link in Telegram opens the page without a new login
            return {"Set-Cookie": f"{COOKIE}={value}; Max-Age={seconds}; Path=/; Secure; HttpOnly; SameSite=Lax"}

        def _login(self, status: int = 200, problem: str = "") -> None:
            note = f'<p role="alert">{problem}</p>' if problem else "<p>Sandinya ada di chat Telegram bot.</p>"
            page = LOGIN.read_text(encoding="utf-8").replace("<!--pesan-->", note)
            self._answer(status, "text/html; charset=utf-8", page.encode())

        def _move(self, place: str, headers: dict[str, str] | None = None) -> None:
            self._answer(303, "text/plain", b"", {"Location": place} | (headers or {}))

        def _answer(self, status: int, kind: str, body: bytes, headers: dict[str, str] | None = None) -> None:
            self.send_response(status)
            fixed = {
                **{"Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store"},
                **{"Content-Security-Policy": policy, "X-Content-Type-Options": "nosniff"},
                **{"Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex"},
            }
            for name, value in (fixed | (headers or {})).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def version_string(self) -> str:
            return "sal"

        def log_message(self, *_: object) -> None:
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def serve(config: Config, port: int, login: bool = False) -> int:
    door = Door(config.folder / "web.json") if login else None
    with make_server(config, port, door) as server:
        print(f"Buka http://127.0.0.1:{server.server_port} (tekan Ctrl+C untuk berhenti)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0
    return 0
