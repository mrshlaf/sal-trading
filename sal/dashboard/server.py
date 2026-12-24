"""A read-only page about the running bot, reachable from this computer only.

It opens the journal in read-only mode and has no buttons, so it cannot influence the bot.
"""

from __future__ import annotations

import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from sal import reports
from sal.config import Config
from sal.core import clock
from sal.core.engines import ENGINE_NAMES
from sal.notify.cards import EXITS, REASONS, day_text, when
from sal.runtime.journal import Journal
from sal.runtime.logs import last_errors

PAGE = Path(__file__).with_name("index.html")
MAX_POINTS = 600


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
        return {
            "label": "LIVE" if config.live else "DEMO",
            "currency": beat.get("currency") or "USC",
            "idr_rate": config.idr_rate,
            "now": now,
            "beat": beat,
            "paused": bool(journal.get("paused")),
            "halted": bool(journal.get("halted")),
            "limits": {"daily_loss": config.limits.daily_loss, "max_drawdown": config.limits.max_drawdown},
            "drawdown": curve[-1]["drawdown"] if curve else 0,
            "day_change": curve[-1]["value"] / performance["day_value"] - 1 if curve and performance else 0,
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
                    "closes": when(t.flat_at),
                }
                for t in journal.active()
            ],
            "trades": [
                {
                    "time": when(t.exit_time),
                    "symbol": t.symbol,
                    "engine": t.engine,
                    "side": "beli" if t.side > 0 else "jual",
                    "r": t.r,
                    "profit": t.profit,
                    "reason": EXITS.get(t.exit_reason, t.exit_reason),
                }
                for t in journal.closed()[-20:][::-1]
            ],
            "signals": [
                {
                    "time": when(s["time"]),
                    "symbol": s["symbol"],
                    "engine": s["engine"],
                    "side": "beli" if s["side"] > 0 else "jual",
                    "result": {"entered": "masuk", "shadow": "dicatat saja"}.get(s["decision"])
                    or REASONS.get(s["reason"], s["reason"] or "diproses"),
                }
                for s in journal.signals(now - 3 * clock.DAY, now)[-20:][::-1]
            ],
            "errors": [entry[:1500] for entry in last_errors(config.folder / "logs", 8)][::-1],
        }
    finally:
        journal.close()


def make_server(config: Config, port: int) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            host = self.headers.get("Host", "")
            if host.rsplit(":", 1)[0] not in ("127.0.0.1", "localhost"):  # another website posing as this page
                self._answer(403, "text/plain", b"ditolak")
            elif self.path == "/":
                self._answer(200, "text/html; charset=utf-8", PAGE.read_bytes())
            elif self.path == "/api/state":
                try:
                    body, status = json.dumps(read_state(config, int(time.time()))).encode(), 200
                except FileNotFoundError as error:
                    body, status = json.dumps({"problem": str(error)}).encode(), 503
                self._answer(status, "application/json", body)
            else:
                self._answer(404, "text/plain", b"tidak ada")

        def _answer(self, status: int, kind: str, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_: object) -> None:
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def serve(config: Config, port: int) -> int:
    with make_server(config, port) as server:
        print(f"Buka http://127.0.0.1:{server.server_port} (tekan Ctrl+C untuk berhenti)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0
    return 0
