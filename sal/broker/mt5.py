"""The real thing: a MetaTrader 5 terminal through the official Python package.

Three habits keep this file honest:
* `None` from the API is an error, never "nothing there";
* an order whose fate is unclear is reported as UNKNOWN, so the bot looks for it instead of sending it again;
* the account that is already logged in is never switched, because another bot may be using that terminal,
  unless the owner says that this terminal belongs to this bot alone (MT5_DEDICATED=1).
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime
from types import ModuleType
from typing import Any

from sal.broker.base import (
    ENGINE_OF_MAGIC,
    FILLED,
    REJECTED,
    UNKNOWN,
    Account,
    BrokerError,
    Exit,
    Order,
    Position,
    Quote,
    Result,
    SetupError,
    Spec,
)
from sal.core.bars import Bar
from sal.core.clock import DAY, HOUR, QUARTER
from sal.data.minutes import Minutes

log = logging.getLogger("sal.mt5")

OK = 1  # last_error() code for success
AUTH_FAILED = -6
NEVER_SENT = {-2, -3, -7, -8}  # invalid arguments, no memory, unsupported, auto trading disabled in the terminal
TRY_AGAIN = {10004, 10020, 10021}  # requote, price changed, no quotes: the server refused, so a retry is safe
UNCLEAR = {10011, 10012, 10031}  # processing error, timeout, no connection
WRONG_FILLING = 10030
ALREADY_CLOSED = 10036
NO_CHANGE = 10025
DONE = {10008, 10009, 10010}
CASH_DEALS = {2, 3, 5, 6}  # balance, credit, correction, bonus
CLOSING_DEALS = {1, 2, 3}  # out, in/out, out by
EXIT_REASONS = {3: "time", 4: "stop", 5: "target", 6: "stop-out"}  # everything else was a person
ATTEMPTS = 3


class MT5Broker:
    def __init__(
        self,
        symbols: list[str],
        *,
        demo: bool | None,  # None accepts any account, for a read-only visitor
        suffixes: tuple[str, ...] = ("c", "m", ""),
        login: int | None = None,
        password: str | None = None,
        server: str | None = None,
        path: str | None = None,
        portable: bool = False,
        dedicated: bool = False,
        read_only: bool = False,
        api: ModuleType | Any | None = None,
        clock=time.time,
        sleep=time.sleep,
    ) -> None:
        if api is None:
            try:
                import MetaTrader5 as api  # Windows only, or Wine
            except ImportError:
                raise SetupError("Paket MetaTrader5 tidak ada. Bot harus jalan di Windows atau di Wine.") from None
        self._api, self._clock, self._sleep = api, clock, sleep
        self._symbols, self._demo, self._suffixes = symbols, demo, suffixes
        self._login, self._password, self._server = login, password, server
        self._path, self._portable, self._dedicated = path, portable, dedicated
        self._read_only = read_only
        self._names: dict[str, str] = {}
        self._bases: dict[str, str] = {}

    # --- connection

    def connect(self) -> None:
        credentials = {"login": self._login, "password": self._password, "server": self._server}
        if not self._initialize():
            code, text = self._api.last_error()
            if code != AUTH_FAILED or not all(credentials.values()):
                raise BrokerError(f"MT5 tidak bisa dibuka: {text} ({code})")
            self._log_in(credentials)  # nobody is logged in here, so this cannot disturb another bot
        info = self._ask("account_info")
        if self._dedicated and self._path and all(credentials.values()) and info.login != self._login:
            if self._ask_list("positions_get"):
                raise SetupError(
                    f"Akun …{info.login % 1000:03d} di terminal ini masih punya posisi terbuka, jadi tidak diganti. "
                    "Pastikan MT5_PATH menunjuk ke terminal khusus bot ini."
                )
            self._log_in(credentials)
            info = self._ask("account_info")
        if self._login and info.login != self._login:
            raise SetupError(
                f"Terminal ini sedang login ke akun …{info.login % 1000:03d}, bukan akun yang diatur. "
                "Bot tidak akan mengganti akun yang sedang dipakai. Pasang terminal MT5 terpisah dan isi MT5_PATH."
            )
        if self._demo is True and info.trade_mode != 0:
            raise SetupError("Profil ini hanya untuk akun DEMO, tapi terminal login ke akun uang asli.")
        if self._demo is False and info.trade_mode != 2:
            raise SetupError("Profil ini untuk akun live, tapi terminal login ke akun demo.")
        if info.margin_mode != 2:
            raise SetupError("Akun harus bertipe hedging, karena dua mesin bisa punya posisi berlawanan.")
        for symbol in self._symbols:
            self._resolve(symbol)

    def _initialize(self, **credentials: Any) -> bool:
        place = (self._path,) if self._path else ()
        portable = {"portable": True} if self._portable else {}
        return bool(self._api.initialize(*place, **credentials, timeout=60_000, **portable))

    def _log_in(self, credentials: dict[str, Any]) -> None:
        if not self._initialize(**credentials):
            code, text = self._api.last_error()
            raise BrokerError(f"Login MT5 gagal: {text} ({code})")

    def disconnect(self) -> None:
        self._api.shutdown()

    def _resolve(self, symbol: str) -> None:
        found = []
        for suffix in self._suffixes:
            info = self._api.symbol_info(symbol + suffix)
            if info is not None and info.trade_mode == 4:  # full trading
                found.append(info.name)
        if not found:
            raise SetupError(f"Simbol {symbol} tidak ada atau tidak bisa ditradingkan di akun ini.")
        name = found[0]
        if not self._api.symbol_select(name, True):
            raise BrokerError(f"{name} tidak bisa ditampilkan di Market Watch")
        self._names[symbol], self._bases[name] = name, symbol

    def _ask(self, function: str, *args: Any, **kwargs: Any) -> Any:
        """Call the API and turn a missing answer into an error."""
        answer = getattr(self._api, function)(*args, **kwargs)
        if answer is None:
            code, text = self._api.last_error()
            raise BrokerError(f"{function}: {text} ({code})")
        return answer

    def _ask_list(self, function: str, *args: Any, **kwargs: Any) -> list:
        """Like `_ask` for calls that return a list. Some versions answer None with "success" for an empty list."""
        answer = getattr(self._api, function)(*args, **kwargs)
        if answer is None:
            code, text = self._api.last_error()
            if code != OK:
                raise BrokerError(f"{function}: {text} ({code})")
            return []
        return list(answer)

    # --- reading

    def account(self) -> Account:
        info, terminal = self._ask("account_info"), self._ask("terminal_info")
        if not terminal.connected:
            raise BrokerError("terminal tidak tersambung ke server broker")
        return Account(
            login=info.login,
            server=info.server,
            currency=info.currency,
            balance=info.balance,
            equity=info.equity,
            demo=info.trade_mode == 0,
            can_trade=bool(terminal.trade_allowed and info.trade_allowed and info.trade_expert),
        )

    def spec(self, symbol: str) -> Spec:
        info = self._ask("symbol_info", self._names[symbol])
        return Spec(
            name=info.name,
            digits=info.digits,
            volume_min=info.volume_min,
            volume_step=info.volume_step,
            volume_max=info.volume_max,
            min_stop=info.trade_stops_level * info.point,
            tradable=info.trade_mode == 4,
        )

    def quote(self, symbol: str) -> Quote:
        tick = self._ask("symbol_info_tick", self._names[symbol])
        if tick.bid <= 0 or tick.ask < tick.bid:
            raise BrokerError(f"harga {symbol} tidak masuk akal: {tick.bid}/{tick.ask}")
        ahead = tick.time - self._clock()
        if ahead > 120:
            raise SetupError(
                f"Jam server broker lebih maju {ahead / 60:.0f} menit dari UTC. Cek jam komputer; "
                "kalau jam komputer benar, broker ini tidak memakai UTC dan belum didukung."
            )
        return Quote(int(tick.time), tick.bid, tick.ask)

    def bars(self, symbol: str, count: int) -> list[Bar]:
        rows = self._ask("copy_rates_from_pos", self._names[symbol], self._api.TIMEFRAME_M15, 0, count + 1)
        now = self._clock()
        bars = [Bar(int(r["time"]), *(float(r[k]) for k in ("open", "high", "low", "close"))) for r in rows]
        return [bar for bar in bars if bar.time + QUARTER <= now][-count:]

    def minutes(self, symbol: str, start: int, end: int) -> Minutes:
        name = self._names[symbol]
        point = self._ask("symbol_info", name).point
        rows = self._ask("copy_rates_range", name, self._api.TIMEFRAME_M1, _utc(start), _utc(end))
        rows = [r for r in rows if start <= r["time"] < end]
        bars = (Bar(int(r["time"]), *(float(r[k]) for k in ("open", "high", "low", "close"))) for r in rows)
        return Minutes.from_bars(bars, [float(r["spread"]) * point for r in rows])

    def loss_per_lot(self, symbol: str, side: int, entry: float, stop: float) -> float:
        kind = self._api.ORDER_TYPE_BUY if side > 0 else self._api.ORDER_TYPE_SELL
        return abs(float(self._ask("order_calc_profit", kind, self._names[symbol], 1.0, entry, stop)))

    def positions(self) -> list[Position]:
        found = []
        for p in self._ask_list("positions_get"):
            if p.magic not in ENGINE_OF_MAGIC:
                continue  # somebody else's position
            found.append(
                Position(
                    ticket=int(p.ticket),
                    symbol=self._bases.get(p.symbol, p.symbol),
                    side=1 if p.type == self._api.POSITION_TYPE_BUY else -1,
                    lots=p.volume,
                    open_time=int(p.time),
                    open_price=p.price_open,
                    stop=p.sl,
                    price=p.price_current,
                    profit=p.profit + p.swap,
                    magic=p.magic,
                    tag=p.comment,
                )
            )
        return found

    def find(self, tag: str, since: int) -> int | None:
        for p in self._ask_list("positions_get"):
            if p.comment == tag:
                return int(p.ticket)
        for deal in self._deals(since):
            if deal.comment == tag and deal.entry == 0:
                return int(deal.position_id)
        return None

    def outcome(self, ticket: int) -> Exit | None:
        deals = self._ask_list("history_deals_get", position=int(ticket))
        entries = [d for d in deals if d.entry == 0]
        exits = [d for d in deals if d.entry in CLOSING_DEALS]
        opened, closed = sum(d.volume for d in entries), sum(d.volume for d in exits)
        if not exits or not entries or closed < opened - 1e-9:
            return None
        last = max(exits, key=lambda d: d.time_msc)
        costs = sum(d.commission + d.swap + getattr(d, "fee", 0.0) for d in deals)
        return Exit(
            time=int(last.time),
            price=sum(d.price * d.volume for d in exits) / closed,
            reason=EXIT_REASONS.get(last.reason, "manual"),
            profit=sum(d.profit for d in deals) + costs,
            costs=costs,
            entry_price=sum(d.price * d.volume for d in entries) / opened,
            entry_time=int(min(d.time for d in entries)),
            lots=opened,
        )

    def cash_flows(self, since: int) -> dict[int, float]:
        return {int(d.ticket): d.profit for d in self._deals(since) if d.type in CASH_DEALS}

    def _deals(self, since: int) -> list:
        return self._ask_list("history_deals_get", _utc(since - HOUR), _utc(int(self._clock()) + DAY))

    # --- trading

    def open(self, order: Order) -> Result:
        api, name = self._api, self._names[order.symbol]
        request = {
            "action": api.TRADE_ACTION_DEAL,
            "symbol": name,
            "volume": float(order.lots),
            "type": api.ORDER_TYPE_BUY if order.side > 0 else api.ORDER_TYPE_SELL,
            "sl": float(order.stop),
            "magic": order.magic,
            "comment": order.tag,
        }
        return self._deal(request, order.side)

    def close(self, position: Position) -> Result:
        api = self._api
        request = {
            "action": api.TRADE_ACTION_DEAL,
            "symbol": self._names.get(position.symbol, position.symbol),
            "volume": float(position.lots),
            "type": api.ORDER_TYPE_SELL if position.side > 0 else api.ORDER_TYPE_BUY,
            "position": int(position.ticket),
            "magic": position.magic,
            "comment": position.tag,
        }
        return self._deal(request, -position.side)

    def set_stop(self, position: Position, stop: float) -> Result:
        request = {
            "action": self._api.TRADE_ACTION_SLTP,
            "symbol": self._names.get(position.symbol, position.symbol),
            "position": int(position.ticket),
            "sl": float(stop),
            "tp": 0.0,
        }
        code, _, detail = self._send(request)
        if code in DONE or code == NO_CHANGE:
            return Result(FILLED, position.ticket)
        return Result(UNKNOWN if code is None or code in UNCLEAR else REJECTED, position.ticket, detail=detail)

    def _deal(self, request: dict, side: int) -> Result:
        """Send a market order. Only repeats after an answer that proves nothing was filled."""
        api = self._api
        info = self._ask("symbol_info", request["symbol"])
        fillings = [
            mode
            for mode, allowed in (
                (api.ORDER_FILLING_IOC, info.filling_mode & 2),
                (api.ORDER_FILLING_FOK, info.filling_mode & 1),
                (api.ORDER_FILLING_RETURN, True),
            )
            if allowed
        ]
        detail = "tidak ada percobaan"
        for attempt in range(ATTEMPTS):
            if attempt:
                self._sleep(0.3)
            tick = self._ask("symbol_info_tick", request["symbol"])
            price = tick.ask if side > 0 else tick.bid
            deviation = max(10, round(2 * (tick.ask - tick.bid) / info.point))
            full = {**request, "price": price, "deviation": deviation, "type_time": api.ORDER_TIME_GTC}
            code, answer, detail = self._send({**full, "type_filling": fillings[0]})
            if code == WRONG_FILLING and len(fillings) > 1:
                fillings.pop(0)
                continue
            if code in DONE:
                return Result(FILLED, int(answer.order), float(answer.price or price), detail)
            if code is None or code in UNCLEAR:
                return Result(UNKNOWN, detail=detail)
            if code not in TRY_AGAIN:
                return Result(REJECTED, detail=detail)
        return Result(REJECTED, detail=detail)

    def _send(self, request: dict) -> tuple[int | None, Any, str]:
        """(return code, answer, text). Code None means that nobody knows what happened."""
        if self._read_only:  # every order, close and stop change passes through here
            return -1, None, "profil ini hanya membaca, tidak ada yang dikirim ke broker"
        answer = self._api.order_send(request)
        if answer is None:
            code, text = self._api.last_error()
            log.warning("order_send tanpa jawaban: %s (%s)", text, code)
            # A request the terminal refused to forward was certainly never executed.
            return (-1 if code in NEVER_SENT else None), None, f"{text} ({code})"
        detail = f"{answer.comment} ({answer.retcode})"
        if answer.retcode not in DONE:
            log.warning("order ditolak: %s", detail)
        return int(answer.retcode), answer, detail


def _utc(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, UTC)
