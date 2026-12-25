"""The bot itself: one loop, one thread, one pass per second.

Order of work in every pass: look at the real positions, close what is due, check the account brakes, and
only then think about new positions. If the first step fails there are no new positions in that pass.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections.abc import Callable
from dataclasses import asdict

from sal import __version__, reports, server_check
from sal.backtest.run import Trade
from sal.backtest.simulate import SLIPPAGE
from sal.broker.base import (
    ENGINE_OF_MAGIC,
    FILLED,
    MAGIC,
    REJECTED,
    Account,
    Broker,
    BrokerError,
    Order,
    Position,
    SetupError,
)
from sal.config import Config, clock_minutes
from sal.core import clock
from sal.core.engines import HISTORY_BARS, Signal, SignalStream, entry_problem
from sal.core.risk import AccountState, Performance, entry_block
from sal.core.sizing import position_size
from sal.notify.cards import Cards, day_text, duration, engine_modes, percent, server_line
from sal.notify.telegram import Messenger
from sal.runtime.advisor import MIN_BARS, RESERVE, TRIES, Advisor, Verdict, facts
from sal.runtime.commands import Commands
from sal.runtime.daycheck import compare, replay_day, replay_retests
from sal.runtime.journal import Journal, TradeRow

log = logging.getLogger("sal.bot")

SETTLE = 2  # seconds after a bar closes before it is read
BAR_PATIENCE = 60  # a bar that has not arrived by then does not exist
MIN_HISTORY = 2500  # M15 bars, about 26 days, so that the 14-session average is complete
QUOTE_AGE = 30
ORDER_PATIENCE = 90  # an order nobody can find after this was never placed
HISTORY_PATIENCE = 600  # a closed position should be in the broker's history by then
ACCOUNT_EVERY, EQUITY_EVERY, HEARTBEAT_EVERY = 15, 300, 10
OFFLINE_ALERT = 60
REPORT_TRIES = 5  # one per minute, then the daily report goes out without the comparison
# Skipped signals that need no message of their own: the rules skip them too, or something else already told the owner.
QUIET = {"near-close", "weekend", "between-sessions", "busy", "not-armed"}
QUIET |= {"ai-no", "ai-off", "ai-budget", "algo-off", "rejected", "error"}


class Bot:
    def __init__(
        self,
        config: Config,
        broker: Broker,
        journal: Journal,
        messenger: Messenger,
        clock_now: Callable[[], float] = time.time,
        live_confirm: str | None = None,
        advisor: Advisor | None = None,
    ) -> None:
        self.config, self.broker, self.journal, self.messenger = config, broker, journal, messenger
        self.now_from = clock_now
        self.live_confirm = live_confirm
        self.advisor = advisor
        self.cards = Cards(config.label, idr_rate=config.idr_rate)
        self.commands = Commands(self)
        self.stopping = threading.Event()

        self.online = False
        self.account = None
        self.performance: Performance | None = None
        self.streams: dict[str, SignalStream] = {}
        self.positions: dict[int, Position] = {}
        self.error_count = 0

        self._started = False
        self._ever_online = False
        self._retry_at, self._retry_delay = 0, 5
        self._offline_since: int | None = None
        self._offline_told = False
        self._synced = False
        self._seen: dict[str, int] = {}  # symbol -> close time of the last bar looked at
        self._todo: list[tuple[int, Signal]] = []
        self._asked: dict[int, int] = {}  # signal -> UTC day on which the AI was asked
        self._verdicts: dict[int, Verdict] = {}
        self._close_after: dict[int, int] = {}
        self._failures: dict[int, int] = {}
        self._gone: dict[int, int] = {}
        self._told: dict[str, int] = {}
        self._next: dict[str, int] = {}
        self._last_equity: float | None = None
        self._odd_jumps = 0
        self._report_tries = 0

    # --- life

    def run(self) -> None:
        while not self.stopping.is_set():
            self.step()
            self.stopping.wait(1.0)
        self.messenger.send(f"🛑 Bot berhenti. {len(self.journal.active())} posisi terbuka tetap dijaga SL di broker.")

    def step(self) -> None:
        now = int(self.now_from())
        if self.online or self._connect(now):
            self._synced = self._part("posisi", self._sync, now)
            for name, work in (
                ("jam tutup", self._close_due),
                ("rem akun", self._protect),
                ("sinyal", self._signals),
                ("laporan", self._schedule),
                ("kabar malam", self._evening),
            ):
                if self.online:  # each part may discover that the connection is gone
                    self._part(name, work, now)
        self._part("perintah", self._take_commands, now)
        self._heartbeat(now)

    def _part(self, name: str, work: Callable[[int], None], now: int) -> bool:
        """Run one part of the loop. A failure in one part must not stop the others."""
        try:
            work(now)
            return True
        except (BrokerError, SetupError) as error:
            self._lost(now, str(error))
        except Exception as error:
            self.problem(name, error, now)
        return False

    def problem(self, part: str, error: Exception | str, now: int) -> None:
        """Log with traceback, and tell the owner, but not every second about the same thing."""
        self.error_count += 1
        log.error("Bagian %s gagal: %s", part, error, exc_info=error if isinstance(error, Exception) else None)
        key = f"{part}:{type(error).__name__ if isinstance(error, Exception) else error}"
        if now - self._told.get(key, -(10**9)) >= self.config.reports.error_alert_minutes * 60:
            self._told[key] = now
            kind = f"{type(error).__name__}: " if isinstance(error, Exception) else ""
            self.messenger.send(self.cards.error(part, f"{kind}{error}"))

    # --- connection

    def _connect(self, now: int) -> bool:
        if now < self._retry_at:
            return False
        try:
            self.broker.connect()
            self.account = self.broker.account()
            self._check_owner(self.account)
        except SetupError as error:
            if not self._ever_online:
                raise  # wrong account or settings: a person has to fix it, restarting does not help
            self._lost(now, str(error))
            return False
        except BrokerError as error:
            self._lost(now, str(error))
            return False
        self.online = self._ever_online = True
        self.cards = Cards(self.cards.label, self.account.currency, self.config.idr_rate)
        if self._offline_told:
            self.messenger.send(f"🔌 Tersambung lagi ke broker setelah {duration(now - self._offline_since)}.")
        self._offline_since, self._offline_told, self._retry_delay = None, False, 5
        if not self._started:
            self._started = True
            self._first_steps(now)
        return True

    def _check_owner(self, account: Account) -> None:
        """A journal belongs to one account. Mixing two accounts would corrupt every number in it."""
        owner = self.journal.get("login")
        if owner is None:
            self.journal.set("login", account.login)
        elif owner != account.login:
            raise SetupError(
                f"Jurnal ini milik akun …{owner % 1000:03d}, tapi terminal login ke …{account.login % 1000:03d}. "
                "Pakai profil lain, atau pindahkan folder runtime profil ini."
            )

    def _lost(self, now: int, reason: str) -> None:
        if self.online or self._offline_since is None:
            log.warning("Koneksi broker bermasalah: %s", reason)
        self.online = False
        self._offline_since = self._offline_since or now
        if now - self._offline_since >= OFFLINE_ALERT and not self._offline_told:
            self._offline_told = True
            self.messenger.send(
                f"🔌 <b>Broker tidak tersambung</b> sejak {duration(now - self._offline_since)} lalu.\n{reason}\n"
                "SL tetap aktif di server broker. Bot terus mencoba."
            )
        self._retry_at = now + self._retry_delay
        self._retry_delay = min(self._retry_delay * 2, 60)

    def _first_steps(self, now: int) -> None:
        if self.journal.get("first_start") is None:
            self.journal.set("first_start", now)
            self.journal.set("report:daily", reports.last_finished_day(now))
        for signal in self.journal.signals(now - clock.DAY, now):
            if signal["decision"] == "new":  # the previous run stopped while it was thinking about this one
                self.journal.decide(signal["id"], "missed", "late")
        modes = "\n".join(f"{symbol}: {engine_modes(modes)}" for symbol, modes in self.config.symbols.items())
        note = ""
        if self.config.account == "paper":
            note = "\n🧪 Simulasi: harga asli dari broker, posisi dan saldo virtual. Tidak ada order yang dikirim."
        elif not self.may_trade():
            note = "\n⚠️ Uang asli belum diizinkan, jadi bot hanya mencatat sinyal."
        if self.advisor:
            note += f"\n🤖 Verifikasi AI aktif, batas {self.cards.idr(self.config.ai.daily_limit_idr)} per hari."
        if self.config.shared_account:
            note += "\n🤝 Akun dipakai bersama bot lain. Batas rugi harian hanya menghitung posisi bot ini."
        self.messenger.send(
            f"🤖 <b>Bot hidup</b> · {self.cards.label} · versi {__version__}\n{modes}\n"
            f"Risiko {percent(self.config.limits.risk_per_trade)} per trade · {self.cards.session_hours(now)}{note}"
        )

    def may_trade(self) -> bool:
        """Real money needs two separate decisions: armed = true in the config and the login in LIVE_CONFIRM."""
        if not self.config.live:
            return True
        return bool(self.config.armed and self.account and self.live_confirm == str(self.account.login))

    # --- positions

    def _sync(self, now: int) -> None:
        """Make the journal agree with the broker. The broker is always right."""
        self.positions = {p.ticket: p for p in self.broker.positions()}
        left = dict(self.positions)
        broken: Exception | None = None
        for trade in self.journal.active():
            position = left.pop(trade.ticket, None) if trade.ticket else None
            if position is None:
                position = next((p for p in left.values() if p.tag == trade.tag), None)
                left.pop(position.ticket if position else 0, None)
            try:
                if position:
                    self._holding(trade, position, now)
                elif trade.status == "planned":
                    self._look_for_order(trade, now)
                else:
                    self._finish(trade, now)
            except (BrokerError, SetupError):
                raise
            except Exception as error:  # one bad trade must not hide the others
                log.exception("Trade %s tidak bisa disinkronkan", trade.tag)
                broken = error
        for position in left.values():
            self._adopt(position, now)
        if broken:
            raise broken

    def _holding(self, t: TradeRow, p: Position, now: int) -> None:
        if t.status == "planned" or t.entry_price is None:
            risk = p.lots * self.broker.loss_per_lot(t.symbol, t.side, p.open_price, t.stop)
            self.journal.update(
                t.id,
                **{"status": "open", "ticket": p.ticket, "lots": p.lots, "risk": risk},
                **{"entry_time": p.open_time, "entry_price": p.open_price},
            )
            t = self.journal.trade(t.id)
            log.info("Terbuka %s %s @ %s lot %s", t.tag, t.symbol, t.entry_price, t.lots)
            stream = self.streams.get(t.symbol)
            atr = stream.atr_m15.value if stream else None
            signal = self.journal.signal(t.signal_id)
            verdict = self.journal.verdict(t.signal_id)
            self.messenger.send(self.cards.opened(t, signal, self.account, atr, self.room_today(), verdict))
        if not p.stop:
            self._restore_stop(t, p, now)
        r = (p.price - t.entry_price) * t.side / abs(t.entry_price - t.stop)
        if r >= 1 and int(r) > int(max(t.best_r, 0)):  # good news at every whole R, once
            self.messenger.send(self.cards.milestone(t, p, r))
            self.journal.update(t.id, best_r=r)
        elif r > t.best_r + 0.05 or r < t.worst_r - 0.05:
            self.journal.update(t.id, best_r=max(r, t.best_r), worst_r=min(r, t.worst_r))

    def _restore_stop(self, t: TradeRow, p: Position, now: int) -> None:
        """A position without a stop is an emergency: put the stop back, or get out."""
        failures = self._failures.get(t.id, 0)
        beyond = (p.price - t.stop) * t.side <= 0
        if not beyond and failures < 3:
            if self.broker.set_stop(p, t.stop).status == FILLED:
                self._failures.pop(t.id, None)
                self.problem("SL", f"SL {t.symbol} {t.engine} hilang, sudah dipasang lagi di {t.stop}", now)
                return
            self._failures[t.id] = failures + 1
            return
        self.problem("SL", f"SL {t.symbol} {t.engine} tidak bisa dipasang, posisi ditutup", now)
        self._close(t, "no-stop", now)

    def _look_for_order(self, t: TradeRow, now: int) -> None:
        """The answer to an order never came. Search for it; do not send it again."""
        ticket = self.broker.find(t.tag, t.created_at)
        if ticket:
            self.journal.update(t.id, status="open", ticket=ticket)
        elif now - t.created_at > ORDER_PATIENCE:
            self.journal.update(t.id, status="rejected", note="tidak pernah sampai ke broker")
            if t.signal_id:
                self.journal.decide(t.signal_id, "skipped", "rejected")
            self.problem("order", f"Order {t.symbol} {t.engine} tidak pernah sampai ke broker", now)

    def _finish(self, t: TradeRow, now: int) -> None:
        end = self.broker.outcome(t.ticket)
        if end is None:
            if now - self._gone.setdefault(t.id, now) > HISTORY_PATIENCE:
                self.problem("riwayat", f"Posisi {t.symbol} {t.engine} sudah tidak ada, tapi belum ada di riwayat", now)
            return
        entry, lots = t.entry_price or end.entry_price, end.lots or t.lots
        risk = t.risk if t.entry_price else lots * self.broker.loss_per_lot(t.symbol, t.side, entry, t.stop)
        r = (end.price - entry) * t.side / abs(entry - t.stop) + end.costs / risk
        self.journal.update(
            t.id,
            **{"status": "closed", "entry_price": entry, "lots": lots, "risk": risk},
            **{"entry_time": t.entry_time or end.entry_time, "exit_time": end.time, "exit_price": end.price},
            **{"exit_reason": t.closing if end.reason == "time" and t.closing else end.reason},
            **{"profit": end.profit, "costs": end.costs, "r": r},
            **{"best_r": max(t.best_r, r), "worst_r": min(t.worst_r, r)},
        )
        for memory in (self._gone, self._failures, self._close_after):
            memory.pop(t.id, None)
        t = self.journal.trade(t.id)
        log.info("Tertutup %s %s %.2fR (%s)", t.tag, t.symbol, t.r, t.exit_reason)
        self.messenger.send(self.cards.closed(t, self.today(now)))
        self._next["account"] = 0

    def _adopt(self, p: Position, now: int) -> None:
        """A position with our mark that the journal does not hold as open, for example after a lost journal."""
        known = self.journal.by_tag(p.tag) if p.tag else None
        if known and known.status == "rejected":
            self.journal.update(known.id, status="planned", ticket=p.ticket, note="ternyata masuk")
            return
        stop, guessed = p.stop, False
        if not stop:
            stream = self.streams.get(p.symbol)
            width = 2 * stream.atr_h1.value if stream else p.open_price * 0.01
            stop, guessed = round(p.price - p.side * width, self.broker.spec(p.symbol).digits), True
        tag = p.tag if p.tag and not known else f"adopsi-{p.ticket}"
        self.journal.plan(
            **{"tag": tag, "symbol": p.symbol, "engine": ENGINE_OF_MAGIC[p.magic], "trigger": "adopted"},
            **{"side": p.side, "lots": p.lots, "created_at": now, "flat_at": clock.next_flat(p.open_time)},
            **{"wanted_price": p.open_price, "stop": stop, "distance": abs(p.open_price - stop), "spread": 0.0},
            **{"risk": 0.0, "ticket": p.ticket, "note": "diadopsi"},
        )
        extra = " SL tidak ada, jadi dipasang darurat." if guessed else ""
        self.problem("posisi", f"Posisi {p.symbol} #{p.ticket} tidak ada di jurnal, sekarang dijaga bot.{extra}", now)

    def _close_due(self, now: int) -> None:
        for t in self.journal.active():
            if t.status == "open" and (now >= t.flat_at or t.closing):
                self._close(t, t.closing or "time", now)

    def _close(self, t: TradeRow, reason: str, now: int) -> None:
        position = self.positions.get(t.ticket)
        if position is None or now < self._close_after.get(t.id, 0):
            return
        if t.closing != reason:
            self.journal.update(t.id, closing=reason)
        late = now - t.flat_at
        if reason == "time" and late > 120:
            log.warning("%s ditutup terlambat %s", t.tag, duration(late))
        result = self.broker.close(position)
        if result.status == FILLED:
            self._close_after[t.id] = now + 10
            return
        failures = self._failures[t.id] = self._failures.get(t.id, 0) + 1
        self._close_after[t.id] = now + min(2 * failures, 30)
        if failures in (3, 20, 100):
            self.problem("tutup", f"{t.symbol} {t.engine} belum bisa ditutup ({failures}x): {result.detail}", now)

    def request_close(self, trade_ids: list[int], reason: str = "command") -> None:
        for trade_id in trade_ids:
            self.journal.update(trade_id, closing=reason)

    # --- account brakes

    def _protect(self, now: int) -> None:
        if not self._due("account", now, ACCOUNT_EVERY) and self.performance:
            return
        account = self.broker.account()
        self._check_owner(account)
        deposits = self._new_deposits(now)
        flow = sum(deposits.values())
        if self._halfway(account.equity, flow):
            self._next["account"] = now + 2
            return
        self.account, self._last_equity = account, account.equity
        self._remember_deposits(deposits, now)
        day = clock.trading_day(now)
        if self.performance is None:
            saved = self.journal.get("performance")
            self.performance = Performance(**saved) if saved else Performance.start(account.equity, day)
        value = self.performance.update(account.equity, day, flow)
        drawdown = self.performance.drawdown(account.equity)
        self.journal.set("performance", asdict(self.performance))
        if self._due("equity", now, EQUITY_EVERY):
            self.journal.add_equity(now, account.balance, account.equity, value, drawdown)
        limits = self.config.limits
        if drawdown >= limits.max_drawdown and not self.journal.get("halted"):
            self.journal.set("halted", True)
            self.messenger.send(
                f"🚨 <b>Rem drawdown aktif</b> · {self.cards.label}\nAkun turun {percent(drawdown, 1)} dari puncak. "
                "Bot berhenti buka posisi baru. Posisi yang ada tetap dijaga.\n"
                "Cek dulu laporannya sebelum menekan 🟢 Buka Kunci."
            )
        change = self._day_change(account.equity)
        if change <= -limits.daily_loss and self.journal.get("daily_loss_day") != day:
            self.journal.set("daily_loss_day", day)
            self.messenger.send(
                f"🛑 Rugi hari ini {percent(-change)} sudah melewati batas {percent(limits.daily_loss)}. "
                "Tidak ada posisi baru sampai hari trading berikutnya."
            )

    def _day_change(self, equity: float) -> float:
        """Today's result as a fraction. On a shared account only our own trades count.

        The drawdown brake keeps looking at the whole account, whoever lost the money.
        """
        if not self.config.shared_account:
            return self.performance.day_change(equity)
        own = self._own_today()
        day, forgiven = self.journal.get("own_day_reset", [None, 0.0])
        if day == clock.trading_day(int(self.now_from())):
            own -= forgiven
        return own / max(equity - own, 1e-9)

    def _own_today(self) -> float:
        """No position of ours lives through the end of a trading day, so everything open was opened today."""
        floating = sum(p.profit for p in self.positions.values())
        return self.today(int(self.now_from())).profit + floating

    def _halfway(self, equity: float, flow: float) -> bool:
        """The terminal shows a deposit in the balance and in the history at slightly different moments.

        A jump that the known deposits do not explain is looked at again before it counts as profit or loss.
        """
        last = self._last_equity
        if last and abs(equity - last - flow) > 0.03 * last and self._odd_jumps < 3:
            self._odd_jumps += 1
            return True
        self._odd_jumps = 0
        return False

    def _new_deposits(self, now: int) -> dict[str, float]:
        since = min(now - clock.DAY, self.journal.get("deposits_checked", now) - clock.DAY)
        flows = {str(i): amount for i, amount in self.broker.cash_flows(since).items()}
        seen = self.journal.get("deposits_seen")
        if seen is None:  # everything before the first start is simply the starting balance
            self.journal.set("deposits_seen", list(flows))
            return {}
        return {i: amount for i, amount in flows.items() if i not in seen}

    def _remember_deposits(self, deposits: dict[str, float], now: int) -> None:
        if deposits:
            self.journal.set("deposits_seen", [*self.journal.get("deposits_seen", []), *deposits][-500:])
            total = sum(deposits.values())
            word = "setoran" if total > 0 else "penarikan"
            self.messenger.send(f"💵 Tercatat {word} {self.cards.money(abs(total))}.")
        self.journal.set("deposits_checked", now)

    def account_state(self) -> AccountState:
        trades = self.journal.active()
        equity = self.account.equity if self.account else 0.0
        measured = self.performance if equity > 0 else None
        return AccountState(
            equity=equity,
            day_change=self._day_change(equity) if measured else 0.0,
            drawdown=measured.drawdown(equity) if measured else 0.0,
            open_risk=sum(t.risk for t in trades),
            open_positions=len(trades),
            paused=bool(self.journal.get("paused", False)),
            halted=bool(self.journal.get("halted", False)),
        )

    def room_today(self) -> float:
        """Money that may still be lost before the daily brake closes the door."""
        state = self.account_state()
        return max(0.0, self.config.limits.daily_loss + state.day_change) * state.equity

    def reset_brakes(self) -> None:
        """Measure today's loss and the drawdown from here. Only a person may ask for this."""
        if self.performance and self.account:
            self.performance.forgive(self.account.equity)
            self.performance.day_value = self.performance.value(self.account.equity)
            self.journal.set("performance", asdict(self.performance))
        self.journal.set("own_day_reset", [clock.trading_day(int(self.now_from())), self._own_today()])
        self.journal.set("halted", False)
        self.journal.set("daily_loss_day", None)

    # --- signals

    def _signals(self, now: int) -> None:
        closed = now - now % clock.QUARTER
        if now - closed >= SETTLE:
            for symbol in self.config.symbols:
                if self._seen.get(symbol, 0) < closed:
                    try:
                        self._read_bars(symbol, closed, now)
                    except BrokerError as error:
                        if now - closed >= BAR_PATIENCE:  # one quiet symbol must not stop the others
                            self._seen[symbol] = closed  # the next bar catches up on this one
                            self.problem("harga", f"{symbol}: {error}", now)
        if self._todo and self._synced:
            self._decide(now)

    def _read_bars(self, symbol: str, closed: int, now: int) -> None:
        stream = self.streams.get(symbol)
        wanted = HISTORY_BARS
        if stream:
            wanted = min(HISTORY_BARS, (closed - stream.last_bar.time) // clock.QUARTER + 3)
        bars = self.broker.bars(symbol, wanted)
        arrived = bool(bars) and bars[-1].time + clock.QUARTER >= closed
        if not arrived and now - closed < BAR_PATIENCE:
            return  # look again in the next pass
        if stream:
            known = [bar for bar in bars if bar.time == stream.last_bar.time]
            if not known or known[0] != stream.last_bar:
                log.warning("%s: bar terakhir berubah atau terputus, indikator dihitung ulang", symbol)
                stream, bars = None, self.broker.bars(symbol, HISTORY_BARS)
        if stream is None:
            if len(bars) < MIN_HISTORY:
                raise BrokerError(f"riwayat M15 {symbol} baru {len(bars)} bar, butuh {MIN_HISTORY}")
            stream = self.streams[symbol] = SignalStream(symbol)
        key = f"processed:{symbol}"
        done = self.journal.get(key, now - self.config.limits.max_entry_delay)
        for bar in bars:
            if stream.last_bar and bar.time <= stream.last_bar.time:
                continue
            for signal in stream.on_bar(bar):
                if signal.time > done:
                    self._register(signal, now)
        self.journal.set(key, stream.last_bar.time + clock.QUARTER)
        self._seen[symbol] = closed

    def _register(self, signal: Signal, now: int) -> None:
        mode = self.config.mode(signal.symbol, signal.engine)
        if mode == "off":
            return
        signal_id = self.journal.add_signal(signal, now)
        if signal_id is None:
            return
        log.info("Sinyal %s %s %s arah %+d", signal.symbol, signal.engine, signal.trigger, signal.side)
        if mode == "shadow":
            self.journal.decide(signal_id, "shadow")
        else:
            self._todo.append((signal_id, signal))

    def _decide(self, now: int) -> None:
        sent, left_out = False, []
        for item in list(self._todo):
            signal_id, signal = item
            if now - signal.time > self.config.limits.max_entry_delay:
                unanswered = signal_id in self._asked and signal_id not in self._verdicts
                decision, reason = ("skipped", "ai-off") if unanswered else ("missed", "late")
            else:
                try:
                    outcome = self._enter(signal, signal_id, now)
                    if outcome is None:
                        continue  # the AI is still thinking
                    decision, reason = outcome
                except BrokerError as error:
                    log.warning("Belum bisa memproses sinyal %s %s: %s", signal.symbol, signal.engine, error)
                    continue  # try again until the signal is too old
                except Exception as error:
                    self.problem("sinyal", error, now)
                    decision, reason = "skipped", "error"
            self._todo.remove(item)
            self._asked.pop(signal_id, None)
            self._verdicts.pop(signal_id, None)
            self.journal.decide(signal_id, decision, reason)
            sent = sent or decision == "entered"
            log.info("%s %s: %s %s", signal.symbol, signal.engine, decision, reason)
            if decision != "entered" and reason not in QUIET:
                left_out.append((signal, reason))
        if left_out:  # one message, also for everything that was missed while the bot was off
            self.messenger.send(self.cards.skipped(left_out))
        if sent:
            self._sync(now)

    def _enter(self, s: Signal, signal_id: int, now: int) -> tuple[str, str] | None:
        """Decision and reason, or None when the AI has not answered yet and all of this has to be done again."""
        limits = self.config.limits
        problem = entry_problem(s.engine, now)
        if problem:
            return "skipped", problem
        if any(t.symbol == s.symbol and t.engine == s.engine for t in self.journal.active()):
            return "skipped", "busy"
        if not self.may_trade():
            return "skipped", "not-armed"
        self.account = self.broker.account()
        self._check_owner(self.account)
        state = self.account_state()
        problem = entry_block(state, limits)
        if problem:
            return "skipped", problem
        if not self.account.can_trade:
            self.problem("izin", "Algo Trading di terminal MT5 mati, order tidak bisa dikirim", now)
            return "skipped", "algo-off"

        spec, quote = self.broker.spec(s.symbol), self.broker.quote(s.symbol)
        if not spec.tradable:
            return "skipped", "not-tradable"
        if now - quote.time > QUOTE_AGE:
            return "skipped", "stale-quote"
        if quote.spread > limits.max_spread_share * s.distance:
            return "skipped", "spread"
        if s.distance <= spec.min_stop:
            return "skipped", "stop-too-close"

        slip = SLIPPAGE * quote.spread
        price = quote.ask if s.side > 0 else quote.bid
        stop = round(quote.bid - s.distance if s.side > 0 else quote.ask + s.distance, spec.digits)
        loss = self.broker.loss_per_lot(s.symbol, s.side, price + s.side * slip, stop)
        size = position_size(
            *(state.equity * limits.risk_per_trade, loss, spec.volume_min, spec.volume_step, spec.volume_max),
            overrun=limits.min_lot_overrun,
        )
        problem = size.problem or entry_block(state, limits, size.risk)
        if problem:
            return "skipped", problem

        tag = order_tag(s)
        if self.journal.by_tag(tag) or self.broker.find(tag, s.time):
            return "skipped", "duplicate"
        if self.advisor:
            opinion = self._second_opinion(s, signal_id, quote.spread, now)
            if opinion != "":
                return ("skipped", opinion) if opinion else None
        trade_id = self.journal.plan(
            **{"signal_id": signal_id, "tag": tag, "symbol": s.symbol, "engine": s.engine, "trigger": s.trigger},
            **{"side": s.side, "lots": size.lots, "created_at": now, "flat_at": clock.next_flat(now)},
            **{"wanted_price": price, "stop": stop, "distance": s.distance, "spread": quote.spread, "risk": size.risk},
        )
        try:
            result = self.broker.open(Order(s.symbol, s.side, size.lots, stop, MAGIC[s.engine], tag))
        except BrokerError:  # raised only when nothing was sent, so trying again is safe
            self.journal.forget(trade_id)
            raise
        if result.status == REJECTED:
            self.journal.update(trade_id, status="rejected", note=result.detail)
            self.problem("order", f"Broker menolak {s.symbol} {s.engine}: {result.detail}", now)
            return "skipped", "rejected"
        if result.status == FILLED:
            self.journal.update(trade_id, ticket=result.ticket)
        else:
            log.warning("Nasib order %s belum jelas: %s", tag, result.detail)
        return "entered", ""

    # --- the AI

    def _second_opinion(self, s: Signal, signal_id: int, spread: float, now: int) -> str | None:
        """Empty when the order may go, the reason to skip this signal, or None while the AI is thinking."""
        verdict = self._verdicts.get(signal_id)
        if verdict is None:
            if signal_id not in self._asked:
                if self.ai_spent(now) + TRIES * RESERVE > self.config.ai.daily_limit_idr:
                    return self._judge(s, signal_id, Verdict(None, "batas biaya harian habis"), "ai-budget", now)
                bars = [b for b in self.broker.bars(s.symbol, MIN_BARS + 3) if b.time < s.time][-MIN_BARS:]
                data = facts(s, bars, self.streams[s.symbol].outlook(now), spread, now)
                self._asked[signal_id] = self._ai_day(now)
                self._ai_pay(TRIES * RESERVE, now)  # set aside, so a crash can not make an answer free
                self.advisor.ask(signal_id, data)
            verdict = self.advisor.answer(signal_id)
            if verdict is None:
                return None
            if self._asked[signal_id] == self._ai_day(now):
                self._ai_pay(verdict.cost - TRIES * RESERVE, now)
        return self._judge(s, signal_id, verdict, "ai-off", now)

    def _judge(self, s: Signal, signal_id: int, verdict: Verdict, silent: str, now: int) -> str:
        """Write a new verdict down once. `silent` is the reason to skip when there is no answer."""
        blocked = not verdict.approve if verdict.approve is not None else self.config.ai.without_answer == "skip"
        if signal_id not in self._verdicts:
            self._verdicts[signal_id] = verdict
            values = {"approve": verdict.approve, "confidence": verdict.confidence, "reason": verdict.reason}
            values |= {"cost": verdict.cost, "seconds": verdict.seconds, "model": self.config.ai.model}
            self.journal.save_verdict(signal_id, time=now, **values)
            log.info("AI %s %s: %s, %s", s.symbol, s.engine, verdict.approve, verdict.reason)
            if verdict.approve is not True:
                self.messenger.send(self.cards.ai_verdict(s, verdict.approve, verdict.reason, blocked))
        if not blocked:
            return ""
        return silent if verdict.approve is None else "ai-no"

    @staticmethod
    def _ai_day(now: int) -> int:
        return now // clock.DAY

    def ai_spent(self, now: int) -> float:
        """Rupiah spent on the AI since 00:00 UTC."""
        day, spent = self.journal.get("ai_spent", [None, 0.0])
        return spent if day == self._ai_day(now) else 0.0

    def _ai_pay(self, rupiah: float, now: int) -> None:
        self.journal.set("ai_spent", [self._ai_day(now), max(0.0, self.ai_spent(now) + rupiah)])

    # --- reports

    def _schedule(self, now: int) -> None:
        local = clock.jakarta(now)
        day = reports.last_finished_day(now)
        last = self.journal.get("report:daily", day)
        overdue = last < day - 1
        if last >= day or (not overdue and local.hour * 60 + local.minute < clock_minutes(self.config.reports.daily)):
            return
        if not self._due("report", now, 60):
            return
        try:
            for symbol, modes in self.config.symbols.items():
                for missed in range(max(last + 1, day - 6), day + 1):
                    self._check_day(symbol, modes, missed, now)
        except BrokerError as error:  # old prices can be missing while everything else works
            self._report_tries += 1
            if self._report_tries < REPORT_TRIES:
                log.warning("Hitung ulang hari kemarin belum bisa: %s", error)
                return
            self.problem("hitung ulang", f"Laporan dikirim tanpa hitung ulang. {error}", now)
        self._report_tries = 0
        self.journal.set("report:daily", day)
        self._send_reports(last, day)
        self._backup(now)

    def _check_day(self, symbol: str, modes: dict[str, str], day: int, now: int) -> None:
        signals, trades = replay_day(self.broker, symbol, day, now)
        engines = {engine for engine, mode in modes.items() if mode != "off"}
        if "D" in engines:
            trades += self._retests(symbol, day, now)
        self.journal.save_paper(day, symbol, [t for t in trades if t.engine in engines])
        start, end = clock.trading_day_start(day), clock.trading_day_start(day + 1)
        recorded = [s for s in self.journal.signals(start, end) if s["symbol"] == symbol]
        matched, missing, extra = compare(signals, recorded, engines, self.journal.get("first_start", 0))
        self.journal.save_check(day, symbol, matched, missing, extra)
        if missing or extra:
            log.warning("%s %s: sinyal kurang %s, sinyal lebih %s", symbol, day_text(day), missing, extra)

    def _retests(self, symbol: str, day: int, now: int) -> list[Trade]:
        """Engine D never touches money, so trouble with it may not hold up the report."""
        try:
            return replay_retests(self.broker, symbol, day, now)
        except Exception as error:
            if isinstance(error, BrokerError) and self._report_tries + 1 < REPORT_TRIES:
                raise  # the terminal may still be fetching old prices, so the whole report waits a minute
            self.problem("catatan mesin D", error, now)
            return []

    def _send_reports(self, last: int, day: int) -> None:
        period = reports.summarize(self.journal, day, day)
        weekend = clock.day_label(day).weekday() >= 5
        if not weekend or period.total.trades or period.entered:
            self.messenger.send(self.cards.report(period, f"Laporan {day_text(day)}", errors=self.error_count))
        self.error_count = 0
        for ended in range(last + 1, day + 1):
            if clock.day_label(ended).weekday() == 4:
                first, _ = reports.week_of(ended)
                title = f"Rekap minggu {day_text(first)} - {day_text(ended)}"
                self.messenger.send(self.cards.report(reports.summarize(self.journal, first, ended), title))
                self.messenger.send(self.cards.health(reports.health(self.journal, ended)))
            first, end = reports.month_of(ended)
            if ended == end:
                title = f"Rekap bulan {clock.day_label(first):%m-%Y}"
                self.messenger.send(self.cards.report(reports.summarize(self.journal, first, end), title))

    def _evening(self, now: int) -> None:
        """Once per weekday night: what was traded today, and what every engine is waiting for."""
        at, day = self.config.reports.evening, clock.trading_day(now)
        if not at or clock.day_label(day).weekday() >= 5 or self.journal.get("report:evening") == day:
            return
        start = clock.trading_day_start(day)
        begun = clock.jakarta(start)
        if now < start + (clock_minutes(at) - begun.hour * 60 - begun.minute) % 1440 * 60:
            return
        self.journal.set("report:evening", day)  # first, so trouble with one message can not repeat it every second
        trades = [(t, None) for t in self.journal.closed(start, now + 1)]
        trades += [(t, self.positions.get(t.ticket)) for t in self.journal.active()]
        waits = [
            f"{symbol} {engine['text']}"
            for symbol, found in self.waits(now).items()
            for engine in (found["engines"] if found else [])
            if engine["mode"] == "trade"
        ]
        self.messenger.send(
            self.cards.evening(
                state=self.commands.state_text(),
                trades=trades,
                left_out=reports.not_entered(self.journal.signals(start, now + 1)),
                waits=waits,
                room=self.room_today(),
                server=server_line(server_check.load(self.config.folder), now),
            )
        )

    def _backup(self, now: int) -> None:
        folder = self.config.folder / "backups"
        self.journal.backup(folder / f"journal-{clock.jakarta(now):%Y%m%d}.sqlite")
        for old in sorted(folder.glob("journal-*.sqlite"))[: -self.config.reports.backups]:
            old.unlink()

    # --- small things

    def today(self, now: int) -> reports.Tally:
        return reports.Tally.of(self.journal.closed(clock.trading_day_start(clock.trading_day(now))))

    def _take_commands(self, now: int) -> None:
        for command in self.messenger.take():
            self.commands.handle(command.name, command.argument, now)
        for name, argument in self.journal.take_commands(now):
            self.commands.handle(name, argument, now, trusted=True)

    def _due(self, name: str, now: int, every: int) -> bool:
        if now < self._next.get(name, 0):
            return False
        self._next[name] = now + every
        return True

    def waits(self, now: int) -> dict[str, dict | None]:
        """What every engine is waiting for, in words. None for a symbol without prices yet."""
        held = {(t.symbol, t.engine) for t in self.journal.active()}
        found: dict[str, dict | None] = {}
        for symbol, modes in self.config.symbols.items():
            stream = self.streams.get(symbol)
            if stream is None or stream.last_bar is None:
                found[symbol] = None
                continue
            view = stream.outlook(now)
            engines = [
                {"mode": mode, "text": self.cards.waiting_for(engine, view, now, (symbol, engine) in held)}
                for engine, mode in modes.items()
                if mode != "off"
            ]
            found[symbol] = {"close": view.close, "engines": engines}
        return found

    def _details(self, now: int) -> dict:
        """Facts for the page that only the running bot knows."""
        if not self.account:
            return {}
        return {
            "today": self._own_today(),
            "day_change": self.account_state().day_change,
            "floating": {p.tag: p.profit for p in self.positions.values()},
            "waiting": self.waits(now),
        }

    def _heartbeat(self, now: int) -> None:
        """A small file for the watchdog and `sal status`. It is replaced in one move, so it is never half written."""
        if not self._due("heartbeat", now, HEARTBEAT_EVERY):
            return
        state = {
            "time": now,
            "online": self.online,
            "version": __version__,
            "positions": len(self.positions),
            "equity": self.account.equity if self.account else None,
            "currency": self.account.currency if self.account else None,
            "bars": {symbol: seen for symbol, seen in self._seen.items()},
        }
        try:
            state |= self._details(now)
        except Exception as error:  # the watchdog needs this file more than the page needs its details
            log.info("keterangan untuk halaman pantau gagal dihitung: %s", error)
        path = self.config.folder / "heartbeat.json"
        try:
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps(state), encoding="utf-8")
            os.replace(temporary, path)
        except OSError as error:  # e.g. an antivirus holds the file for a moment
            log.info("heartbeat gagal ditulis: %s", error)


def order_tag(s: Signal) -> str:
    """Same signal, same tag, on every machine and after every restart. At most 31 characters."""
    return f"sal-{s.engine}-{s.symbol[:12]}-{s.time // 60:x}"
