"""`sal check`: looks at everything that can be wrong before the bot runs. It never sends an order."""

from __future__ import annotations

import time
from collections.abc import Callable
from statistics import median

from sal.broker.base import Broker, BrokerError, SetupError
from sal.config import Config
from sal.core import clock
from sal.core.engines import ENGINE_NAMES, HISTORY_BARS
from sal.core.sizing import position_size
from sal.notify.cards import Cards, percent
from sal.notify.telegram import Api, TelegramError
from sal.runtime.advisor import Advisor

GOOD, WARN, BAD = "OK   ", "CEK  ", "GAGAL"


class Report:
    def __init__(self, say: Callable[[str], None] = print) -> None:
        self.failed = 0
        self._say = say

    def line(self, state: str, text: str) -> None:
        self.failed += state == BAD
        self._say(f"[{state}] {text}")


def check(
    config: Config,
    secrets: dict[str, str],
    broker: Broker,
    telegram: Api | None,
    out: Report,
    advisor: Advisor | None = None,
) -> bool:
    out.line(GOOD, f"Konfigurasi {config.profile}: risiko {percent(config.limits.risk_per_trade)} per trade")
    _check_telegram(secrets, telegram, out)
    if advisor:
        _check_ai(config, advisor, out)
    try:
        broker.connect()
        account = broker.account()
    except (BrokerError, SetupError) as error:
        out.line(BAD, f"MT5: {error}")
        return False
    kind = "simulasi, saldo virtual" if config.account == "paper" else "demo" if account.demo else "uang asli"
    cards = Cards(kind, account.currency, config.idr_rate)
    out.line(
        GOOD,
        f"Akun …{account.login % 1000:03d} ({kind}), ekuitas {cards.money(account.equity)}"
        f" ≈ {cards.rupiah(account.equity)}",
    )
    if account.can_trade:
        out.line(GOOD, "Algo Trading menyala")
    else:
        out.line(BAD, "Algo Trading mati. Nyalakan tombolnya di terminal MT5.")
    if config.live:
        _check_live(config, secrets, account.login, out)
    for symbol, modes in config.symbols.items():
        try:
            _check_symbol(config, broker, account.equity, symbol, modes, cards, out)
        except (BrokerError, SetupError) as error:
            out.line(BAD, f"{symbol}: {error}")
    return out.failed == 0


def _check_telegram(secrets: dict[str, str], telegram: Api | None, out: Report) -> None:
    if telegram is None:
        out.line(WARN, "Telegram belum diisi. Bot tetap jalan, pesannya hanya masuk ke log. Isi dengan: sal telegram")
        return
    try:
        out.line(GOOD, f"Telegram tersambung ke @{telegram.call('getMe')['username']}")
    except TelegramError as error:
        out.line(BAD, f"Telegram: {error}")


def _check_ai(config: Config, advisor: Advisor, out: Report) -> None:
    """One real question, about one rupiah."""
    verdict = advisor.judge({"note": "connection test, approve it"})
    limit = Cards.idr(config.ai.daily_limit_idr)
    if verdict.approve is None:
        out.line(BAD, f"AI {config.ai.model}: {verdict.reason}")
    else:
        out.line(GOOD, f"AI {config.ai.model} menjawab dalam {verdict.seconds:.1f} detik, batas {limit} per hari")


def _check_live(config: Config, secrets: dict[str, str], login: int, out: Report) -> None:
    if config.armed and secrets.get("LIVE_CONFIRM") == str(login):
        out.line(WARN, "UANG ASLI diizinkan. Bot akan mengirim order sungguhan.")
    else:
        out.line(WARN, "Uang asli masih terkunci, bot hanya mencatat sinyal.")


def _check_symbol(
    config: Config, broker: Broker, equity: float, symbol: str, modes: dict[str, str], cards: Cards, out: Report
) -> None:
    from sal.backtest.run import find_signals

    spec, quote = broker.spec(symbol), broker.quote(symbol)
    delay = time.time() - quote.time
    if delay > 60:
        out.line(WARN, f"{spec.name}: harga terakhir {delay / 60:.0f} menit lalu, pasar tutup atau jam komputer salah")
    bars = broker.bars(symbol, HISTORY_BARS)
    signals = [s for s in find_signals(symbol, bars) if modes.get(s.engine, "off") != "off"]
    days = (bars[-1].time - bars[0].time) / clock.DAY if bars else 0
    if not signals:
        out.line(
            BAD, f"{spec.name}: riwayat M15 baru {days:.0f} hari. Buka chart M15-nya di MT5, geser ke kiri, coba lagi"
        )
        return
    out.line(GOOD, f"{spec.name}: spread {cards.price(quote.spread)}, riwayat {days:.0f} hari")
    for engine, mode in modes.items():
        stops = [s.distance for s in signals if s.engine == engine]
        if mode != "trade" or not stops:
            continue
        distance = median(stops)
        loss = broker.loss_per_lot(symbol, 1, quote.ask, quote.bid - distance)
        size = position_size(
            *(equity * config.limits.risk_per_trade, loss, spec.volume_min, spec.volume_step, spec.volume_max),
            overrun=config.limits.min_lot_overrun,
        )
        name = f"  {engine} {ENGINE_NAMES[engine]}: SL biasanya {cards.price(distance)}"
        share = quote.spread / distance
        if size.problem:
            needed = spec.volume_min * loss / config.limits.risk_per_trade / config.limits.min_lot_overrun
            out.line(
                WARN, f"{name}, modal kurang. Butuh minimal {cards.money(needed)} supaya sinyal biasa bisa diambil"
            )
        elif share > config.limits.max_spread_share:
            out.line(WARN, f"{name}, spread {percent(share, 0)} dari SL, banyak sinyal akan dilewati")
        else:
            real = size.risk / equity
            out.line(GOOD, f"{name}, lot {size.lots:g}, risiko {cards.money(size.risk)} ({percent(real)})")
