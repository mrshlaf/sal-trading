"""The bot's memory: one SQLite file per profile.

Every order is written here before it is sent, so after a crash the bot knows what it was doing.
Only the running bot writes signals and trades. Other programs may read, or leave a command.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from sal.backtest.run import Trade
from sal.core.engines import Signal

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS signals(
  id INTEGER PRIMARY KEY, symbol TEXT NOT NULL, engine TEXT NOT NULL, trigger TEXT NOT NULL, side INTEGER NOT NULL,
  time INTEGER NOT NULL, price REAL NOT NULL, distance REAL NOT NULL, trend INTEGER NOT NULL, detail TEXT NOT NULL,
  seen_at INTEGER NOT NULL, decision TEXT NOT NULL DEFAULT 'new', reason TEXT NOT NULL DEFAULT '',
  UNIQUE(symbol, engine, trigger, time));
CREATE INDEX IF NOT EXISTS signals_time ON signals(time);
CREATE TABLE IF NOT EXISTS trades(
  id INTEGER PRIMARY KEY, signal_id INTEGER REFERENCES signals(id), tag TEXT NOT NULL UNIQUE,
  symbol TEXT NOT NULL, engine TEXT NOT NULL, trigger TEXT NOT NULL, side INTEGER NOT NULL, lots REAL NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('planned','open','closed','rejected')),
  created_at INTEGER NOT NULL, flat_at INTEGER NOT NULL,
  wanted_price REAL NOT NULL, stop REAL NOT NULL, distance REAL NOT NULL, spread REAL NOT NULL,
  risk REAL NOT NULL, ticket INTEGER, entry_time INTEGER, entry_price REAL, closing TEXT NOT NULL DEFAULT '',
  exit_time INTEGER, exit_price REAL, exit_reason TEXT NOT NULL DEFAULT '', profit REAL, costs REAL, r REAL,
  best_r REAL NOT NULL DEFAULT 0, worst_r REAL NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS trades_status ON trades(status);
CREATE INDEX IF NOT EXISTS trades_exit ON trades(exit_time);
CREATE TABLE IF NOT EXISTS paper(
  day INTEGER NOT NULL, symbol TEXT NOT NULL, engine TEXT NOT NULL, trigger TEXT NOT NULL, side INTEGER NOT NULL,
  signal_time INTEGER NOT NULL, entry_time INTEGER NOT NULL, entry_price REAL NOT NULL, stop REAL NOT NULL,
  exit_time INTEGER NOT NULL, exit_price REAL NOT NULL, exit_reason TEXT NOT NULL, r REAL NOT NULL,
  r_stress REAL NOT NULL, PRIMARY KEY(symbol, engine, signal_time));
CREATE INDEX IF NOT EXISTS paper_day ON paper(day);
CREATE TABLE IF NOT EXISTS checks(
  day INTEGER NOT NULL, symbol TEXT NOT NULL, matched INTEGER NOT NULL, missing INTEGER NOT NULL,
  extra INTEGER NOT NULL, detail TEXT NOT NULL, PRIMARY KEY(day, symbol));
CREATE TABLE IF NOT EXISTS equity(
  time INTEGER PRIMARY KEY, balance REAL NOT NULL, equity REAL NOT NULL, value REAL NOT NULL, drawdown REAL NOT NULL);
CREATE TABLE IF NOT EXISTS verdicts(
  signal_id INTEGER PRIMARY KEY REFERENCES signals(id), time INTEGER NOT NULL, approve INTEGER,
  confidence REAL NOT NULL, reason TEXT NOT NULL, cost REAL NOT NULL, seconds REAL NOT NULL, model TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS commands(
  id INTEGER PRIMARY KEY, time INTEGER NOT NULL, name TEXT NOT NULL, argument TEXT NOT NULL, done INTEGER NOT NULL);
"""
VERSION = 1


@dataclass(slots=True)
class TradeRow:
    id: int
    signal_id: int | None
    tag: str
    symbol: str
    engine: str
    trigger: str
    side: int
    lots: float
    status: str
    created_at: int
    flat_at: int
    wanted_price: float
    stop: float
    distance: float
    spread: float
    risk: float
    ticket: int | None
    entry_time: int | None
    entry_price: float | None
    closing: str  # why the bot asked to close
    exit_time: int | None
    exit_price: float | None
    exit_reason: str
    profit: float | None
    costs: float | None
    r: float | None
    best_r: float
    worst_r: float
    note: str


TRADE_COLUMNS = {f.name for f in fields(TradeRow)}


class Journal:
    def __init__(self, path: Path | str, read_only: bool = False, durable: bool = True) -> None:
        self.path = Path(path)
        if read_only:
            if not self.path.is_file():
                raise FileNotFoundError(f"Belum ada jurnal: {self.path}")
            self._db = sqlite3.connect(f"{self.path.resolve().as_uri()}?mode=ro", uri=True, timeout=10)
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._db = sqlite3.connect(self.path, timeout=10)
            self._db.execute("PRAGMA journal_mode=WAL")
            # An order intent must survive a power cut. Only tests turn this off, for speed.
            self._db.execute(f"PRAGMA synchronous={'FULL' if durable else 'OFF'}")
            found = self._db.execute("PRAGMA user_version").fetchone()[0]
            if found > VERSION:
                raise RuntimeError(f"Jurnal versi {found} dibuat oleh bot yang lebih baru")
            self._db.executescript(SCHEMA)
            self._db.execute(f"PRAGMA user_version={VERSION}")
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys=ON")

    def close(self) -> None:
        self._db.close()

    # --- small values

    def get(self, key: str, default: Any = None) -> Any:
        row = self._db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return default if row is None else json.loads(row["value"])

    def set(self, key: str, value: Any) -> None:
        with self._db:
            self._db.execute(
                "INSERT INTO meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(value)),
            )

    # --- signals

    def add_signal(self, s: Signal, now: int) -> int | None:
        """Row id, or None when this signal was already handled before (for example before a restart)."""
        with self._db:
            cursor = self._db.execute(
                "INSERT OR IGNORE INTO signals(symbol,engine,trigger,side,time,price,distance,trend,detail,seen_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    *(s.symbol, s.engine, s.trigger, s.side, s.time, s.price, s.distance, s.trend),
                    json.dumps(s.detail),
                    now,
                ),
            )
        return cursor.lastrowid if cursor.rowcount else None

    def decide(self, signal_id: int, decision: str, reason: str = "") -> None:
        with self._db:
            self._db.execute("UPDATE signals SET decision=?, reason=? WHERE id=?", (decision, reason, signal_id))

    def signals(self, start: int, end: int) -> list[dict]:
        rows = self._db.execute("SELECT * FROM signals WHERE time>? AND time<=? ORDER BY time, id", (start, end))
        return [{**dict(row), "detail": json.loads(row["detail"])} for row in rows]

    def signal(self, signal_id: int | None) -> dict | None:
        row = self._db.execute("SELECT * FROM signals WHERE id=?", (signal_id,)).fetchone()
        return {**dict(row), "detail": json.loads(row["detail"])} if row else None

    # --- what the AI said about a signal. `approve` is 1, 0, or None when there was no answer

    def save_verdict(self, signal_id: int, **values: Any) -> None:
        with self._db:
            self._write("INSERT OR REPLACE", "verdicts", {"signal_id": signal_id, **values})

    def verdict(self, signal_id: int | None) -> dict | None:
        row = self._db.execute("SELECT * FROM verdicts WHERE signal_id=?", (signal_id,)).fetchone()
        return dict(row) if row else None

    def verdicts(self, start: int, end: int) -> list[dict]:
        """Verdicts with their signal, and `r`: what the rules earned with it, None while that is unknown."""
        rows = self._db.execute(
            "SELECT s.time, s.symbol, s.engine, s.side, s.decision, v.approve, v.confidence, v.reason, v.cost,"
            " v.seconds, v.model, p.r FROM verdicts v JOIN signals s ON s.id=v.signal_id"
            " LEFT JOIN paper p ON p.symbol=s.symbol AND p.engine=s.engine AND p.signal_time=s.time"
            " WHERE s.time>? AND s.time<=? ORDER BY s.time, s.id",
            (start, end),
        )
        return [dict(row) for row in rows]

    # --- trades

    def plan(self, **values: Any) -> int:
        """Write down an order before it is sent."""
        return self._insert("trades", {"status": "planned", **values})

    def update(self, trade_id: int, **values: Any) -> None:
        unknown = set(values) - TRADE_COLUMNS
        if unknown:
            raise ValueError(f"unknown columns {unknown}")
        columns = ", ".join(f"{name}=?" for name in values)
        with self._db:
            self._db.execute(f"UPDATE trades SET {columns} WHERE id=?", (*values.values(), trade_id))

    def forget(self, trade_id: int) -> None:
        """Remove a plan whose order was certainly never sent, so the signal can be tried again."""
        with self._db:
            self._db.execute("DELETE FROM trades WHERE id=? AND status='planned' AND ticket IS NULL", (trade_id,))

    def trade(self, trade_id: int) -> TradeRow:
        return self._trades("id=?", trade_id)[0]

    def active(self) -> list[TradeRow]:
        return self._trades("status IN ('planned','open')")

    def by_tag(self, tag: str) -> TradeRow | None:
        return next(iter(self._trades("tag=?", tag)), None)

    def closed(self, start: int = 0, end: int = 1 << 40) -> list[TradeRow]:
        """Trades that ended with start <= exit time < end."""
        return self._trades("status='closed' AND exit_time>=? AND exit_time<?", start, end, order="exit_time, id")

    def created(self, start: int, end: int) -> list[TradeRow]:
        return self._trades("created_at>=? AND created_at<?", start, end)

    def _trades(self, where: str, *values: Any, order: str = "id") -> list[TradeRow]:
        rows = self._db.execute(f"SELECT * FROM trades WHERE {where} ORDER BY {order}", values)
        return [TradeRow(**dict(row)) for row in rows]

    # --- what the rules would have done

    def save_paper(self, day: int, symbol: str, trades: Iterable[Trade]) -> None:
        with self._db:
            self._db.execute("DELETE FROM paper WHERE day=? AND symbol=?", (day, symbol))
            for t in trades:
                values = {
                    **{"day": day, "symbol": symbol, "engine": t.engine, "trigger": t.trigger, "side": t.side},
                    **{"signal_time": t.signal_time, "entry_time": t.entry_time, "entry_price": t.entry_price},
                    **{"stop": t.stop, "exit_time": t.exit_time, "exit_price": t.exit_price},
                    **{"exit_reason": t.exit_reason, "r": t.r, "r_stress": t.r_stress},
                }
                self._write("INSERT OR REPLACE", "paper", values)

    def paper(self, first_day: int, last_day: int) -> list[dict]:
        rows = self._db.execute(
            "SELECT * FROM paper WHERE day>=? AND day<=? ORDER BY entry_time, engine", (first_day, last_day)
        )
        return [dict(row) for row in rows]

    def save_check(self, day: int, symbol: str, matched: int, missing: list, extra: list) -> None:
        detail = json.dumps({"missing": missing, "extra": extra})
        with self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO checks VALUES(?,?,?,?,?,?)",
                (day, symbol, matched, len(missing), len(extra), detail),
            )

    def checks(self, first_day: int, last_day: int) -> list[dict]:
        rows = self._db.execute("SELECT * FROM checks WHERE day>=? AND day<=? ORDER BY day", (first_day, last_day))
        return [{**dict(row), "detail": json.loads(row["detail"])} for row in rows]

    # --- account history

    def add_equity(self, time: int, balance: float, equity: float, value: float, drawdown: float) -> None:
        with self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO equity VALUES(?,?,?,?,?)", (time, balance, equity, value, drawdown)
            )

    def equity(self, start: int = 0, end: int = 1 << 40) -> list[dict]:
        rows = self._db.execute("SELECT * FROM equity WHERE time>=? AND time<? ORDER BY time", (start, end))
        return [dict(row) for row in rows]

    # --- commands from another program (sal pause, sal resume, ...)

    def push_command(self, name: str, argument: str, now: int) -> None:
        with self._db:
            self._db.execute("INSERT INTO commands(time,name,argument,done) VALUES(?,?,?,0)", (now, name, argument))

    def take_commands(self, now: int, max_age: int = 300) -> list[tuple[str, str]]:
        rows = self._db.execute("SELECT * FROM commands WHERE done=0 ORDER BY id").fetchall()
        if rows:
            with self._db:
                self._db.execute("UPDATE commands SET done=1 WHERE done=0")
        return [(row["name"], row["argument"]) for row in rows if now - row["time"] <= max_age]

    # --- helpers

    def backup(self, target: Path) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        copy = sqlite3.connect(target)
        try:
            self._db.backup(copy)
        finally:
            copy.close()

    def _insert(self, table: str, values: dict) -> int:
        with self._db:
            return self._write("INSERT", table, values)

    def _write(self, verb: str, table: str, values: dict) -> int:
        marks = ",".join("?" * len(values))
        cursor = self._db.execute(f"{verb} INTO {table}({','.join(values)}) VALUES({marks})", tuple(values.values()))
        return cursor.lastrowid
