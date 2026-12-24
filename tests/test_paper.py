"""The paper broker: real prices, pretend positions, and nothing that reaches the real account."""

from dataclasses import replace

import pytest
from helpers import SPREAD_BPS, btc_minutes, make_bot, make_config, ts

from sal.backtest.simulate import SLIPPAGE
from sal.broker.base import FILLED, MAGIC, REJECTED, BrokerError, Order
from sal.broker.paper import PaperBroker
from sal.broker.replay import ReplayBroker, play
from sal.core import clock

START = ts(2026, 11, 3, 6)


class Market(ReplayBroker):
    """Recorded prices. Any attempt to trade is a failure of the test."""

    def _forbidden(self, *_):
        raise AssertionError("an order reached the real account")

    open = close = set_stop = _forbidden


def paper(folder, start=START, balance=100_000):
    market = Market({"BTCUSD": btc_minutes()}, start, balance=5.0, spread_bps=SPREAD_BPS)
    return PaperBroker(market, folder / "paper.json", balance, clock=lambda: market.now), market


def order(broker, side=1, distance=300.0):
    quote = broker.quote("BTCUSD")
    stop = quote.bid - distance if side > 0 else quote.ask + distance
    return Order("BTCUSD", side, 0.5, stop, MAGIC["B"], "sal-B-BTCUSD-1")


@pytest.mark.parametrize("side", [1, -1])
def test_a_round_trip_pays_spread_and_slippage(tmp_path, side):
    broker, market = paper(tmp_path)
    spread = broker.quote("BTCUSD").spread
    result = broker.open(order(broker, side))
    assert result.status == FILLED
    assert broker.close(broker.positions()[0]).status == FILLED
    assert broker.account().balance - 100_000 == pytest.approx(-0.5 * spread * (1 + 2 * SLIPPAGE))
    assert broker.outcome(result.ticket).profit == pytest.approx(broker.account().balance - 100_000)
    assert market.balance == 5.0
    assert broker.close(replace_ticket(broker, result.ticket)).status == REJECTED


def replace_ticket(broker, ticket):
    probe = broker.open(order(broker))
    position = replace(next(p for p in broker.positions() if p.ticket == probe.ticket), ticket=ticket)
    return position


def test_equity_follows_the_real_price(tmp_path):
    broker, market = paper(tmp_path)
    broker.open(order(broker, distance=5000))
    market.advance(START + 1800)
    held = broker.positions()[0]
    assert held.price == broker.quote("BTCUSD").bid
    assert broker.account().equity == pytest.approx(100_000 + (held.price - held.open_price) * 0.5)


def first_touch(stop, start):
    m = btc_minutes()
    return next(m.time[i] for i in range(m.find(start), len(m)) if m.low[i] <= stop)


@pytest.mark.parametrize("off", [False, True])
def test_stop_is_hit_while_watching_and_while_switched_off(tmp_path, off):
    broker, market = paper(tmp_path)
    wanted = order(broker, distance=250)
    ticket = broker.open(wanted).ticket
    touched = first_touch(wanted.stop, START + 60)
    if off:  # nobody looks for hours, and the program starts again
        market.advance(touched + 6 * clock.HOUR)
        broker = PaperBroker(market, tmp_path / "paper.json", clock=lambda: market.now)
    else:
        while market.now < touched + 60:
            market.advance(market.now + 20)
            broker.positions()
    assert broker.positions() == []
    end = broker.outcome(ticket)
    assert end.reason == "stop"
    assert abs(end.time - touched) <= 60
    assert end.price <= wanted.stop
    assert broker.find(wanted.tag, 0) == ticket


def test_positions_and_balance_survive_a_restart(tmp_path):
    broker, market = paper(tmp_path)
    broker.open(order(broker, distance=5000))
    again = PaperBroker(market, tmp_path / "paper.json", balance=1.0, clock=lambda: market.now)
    assert again.positions() == broker.positions()
    assert again.account() == broker.account()


def test_no_answer_is_not_an_empty_list(tmp_path):
    broker, market = paper(tmp_path)
    broker.open(order(broker))
    market.online = False
    with pytest.raises(BrokerError):
        broker.positions()
    with pytest.raises(BrokerError):
        broker.account()


def test_the_whole_bot_on_paper(tmp_path):
    """Two days, every message in place, and the real account untouched."""
    broker, market = paper(tmp_path)
    config = replace(make_config(tmp_path), account="paper")
    bot, _, inbox = make_bot(tmp_path, START, broker=market, config=config)
    bot.broker = broker
    play(bot.step, market, START, START + 2 * clock.DAY)
    closed = bot.journal.closed()
    assert len(closed) >= 5
    assert inbox.containing("Error") == []
    assert "Tidak ada order yang dikirim" in inbox.texts[0]
    assert len(inbox.containing("OPEN POSITION")) == len(closed) + len(bot.journal.active())
    assert len(inbox.containing("TRANSAKSI SELESAI")) == len(closed)
    assert len(inbox.containing("POSISI BERJALAN")) >= sum(t.best_r >= 1 and t.r >= 1 for t in closed)
    assert sum(t.profit for t in closed) == pytest.approx(broker.account().balance - 100_000)
    assert market.balance == 5.0
    period_gap = [text for text in inbox.containing("Nyata dibanding hitungan")]
    assert period_gap  # the daily exam compares paper fills with the rules
