"""The MetaTrader adapter against a pretend terminal. No order can leave this computer."""

from collections import namedtuple
from types import SimpleNamespace

import pytest

from sal.broker.base import FILLED, MAGIC, REJECTED, UNKNOWN, BrokerError, Order, SetupError
from sal.broker.mt5 import MT5Broker

NOW = 1_780_000_000
Row = dict


class Terminal(SimpleNamespace):
    """Just enough of the MetaTrader5 module."""

    TIMEFRAME_M1, TIMEFRAME_M15 = 1, 15
    ORDER_TYPE_BUY = POSITION_TYPE_BUY = 0
    ORDER_TYPE_SELL = 1
    TRADE_ACTION_DEAL, TRADE_ACTION_SLTP = 1, 6
    ORDER_FILLING_FOK, ORDER_FILLING_IOC, ORDER_FILLING_RETURN = 0, 1, 2
    ORDER_TIME_GTC = 0

    def __init__(self, **change):
        super().__init__(
            error=(1, "Success"),
            initialize_answers=[],
            initialized=[],
            account=dict(
                **{"login": 777, "server": "Demo", "currency": "USC", "balance": 1500.0, "equity": 1490.0},
                **{"trade_mode": 0, "margin_mode": 2, "trade_allowed": True, "trade_expert": True},
            ),
            terminal={"connected": True, "trade_allowed": True},
            symbols=["BTCUSDc", "ETHUSDc"],
            tick=dict(time=NOW, bid=100.0, ask=101.0),
            rates=[],
            open_positions=[],
            deals=[],
            answers=[],
            requests=[],
        )
        self.__dict__.update(change)

    def initialize(self, *args, **kwargs):
        self.initialized.append((args, kwargs))
        return self.initialize_answers.pop(0) if self.initialize_answers else True

    def shutdown(self):
        self.closed = True

    def last_error(self):
        return self.error

    def account_info(self):
        return self.account and SimpleNamespace(**self.account)

    def terminal_info(self):
        return SimpleNamespace(**self.terminal)

    def symbol_info(self, name):
        if name not in self.symbols:
            return None
        return SimpleNamespace(
            **{"name": name, "trade_mode": 4, "digits": 2, "point": 0.01, "volume_min": 0.01, "volume_step": 0.01},
            **{"volume_max": 200.0, "trade_stops_level": 50, "filling_mode": 3},
        )

    def symbol_select(self, name, on):
        return True

    def symbol_info_tick(self, name):
        return self.tick and SimpleNamespace(**self.tick)

    def copy_rates_from_pos(self, name, frame, start, count):
        return self.rates and self.rates[-count:]

    def copy_rates_range(self, name, frame, start, end):
        return [r for r in self.rates if start.timestamp() <= r["time"] <= end.timestamp()]

    def order_calc_profit(self, kind, name, volume, entry, stop):
        return (stop - entry) * volume * (1 if kind == 0 else -1)

    def positions_get(self):
        return self.open_positions

    def history_deals_get(self, *args, position=None):
        if self.deals is None or position is None:
            return self.deals
        return [d for d in self.deals if d.position_id == position]

    def order_send(self, request):
        self.requests.append(request)
        code = self.answers.pop(0) if self.answers else 10009
        if code is None:
            return None
        return SimpleNamespace(retcode=code, order=9001, deal=1, price=101.2, comment="ok")


def position(**change):
    values = dict(
        **{
            "ticket": 9001,
            "symbol": "BTCUSDc",
            "type": 0,
            "volume": 0.02,
            "time": NOW,
            "price_open": 101.0,
            "sl": 90.0,
        },
        **{"price_current": 105.0, "profit": 0.08, "swap": -0.01, "magic": MAGIC["B"], "comment": "sal-B-BTCUSD-1"},
    )
    return SimpleNamespace(**{**values, **change})


Deal = namedtuple(
    "Deal", "ticket position_id entry type time time_msc price volume profit commission swap fee reason comment"
)


def deal(ticket, entry, price, volume=0.02, **change):
    values = dict(
        **{"position_id": 9001, "type": 0, "time": NOW + ticket, "time_msc": (NOW + ticket) * 1000, "profit": 0.0},
        **{"commission": 0.0, "swap": 0.0, "fee": 0.0, "reason": 3, "comment": ""},
    )
    return Deal(ticket=ticket, entry=entry, price=price, volume=volume, **{**values, **change})


def broker(api, connected=True, **options):
    options = {"demo": True, "login": 777, "api": api, "clock": lambda: NOW, "sleep": lambda _: None, **options}
    b = MT5Broker(["BTCUSD"], **options)
    if connected:
        b.connect()
    return b


ORDER = Order("BTCUSD", 1, 0.02, 90.0, MAGIC["B"], "sal-B-BTCUSD-1")

# --- connecting


def test_connect_finds_the_symbol_with_its_suffix():
    b = broker(Terminal(symbols=["BTCUSDm"]))
    assert b.spec("BTCUSD").name == "BTCUSDm"
    assert b.spec("BTCUSD").min_stop == 0.5


@pytest.mark.parametrize(
    ("account", "words"),
    [
        ({"login": 1}, "sedang login ke akun"),
        ({"trade_mode": 2}, "hanya untuk akun DEMO"),
        ({"margin_mode": 0}, "hedging"),
    ],
)
def test_wrong_account_is_refused(account, words):
    api = Terminal()
    api.account = {**api.account, **account}
    with pytest.raises(SetupError, match=words):
        broker(api)
    assert all("login" not in kwargs for _, kwargs in api.initialized)  # never logs in over an existing session


def test_live_profile_refuses_a_demo_account():
    with pytest.raises(SetupError, match="akun live"):
        broker(Terminal(), demo=False)


def test_unknown_symbol():
    with pytest.raises(SetupError, match="BTCUSD"):
        broker(Terminal(symbols=[]))


def test_logs_in_only_when_nobody_is_logged_in():
    api = Terminal(initialize_answers=[False, True], error=(-6, "Authorization failed"))
    broker(api, password="rahasia", server="Demo", path="C:/mt5/terminal64.exe")
    (first_place, first), (_, second) = api.initialized
    assert first_place == ("C:/mt5/terminal64.exe",)
    assert "login" not in first
    assert (second["login"], second["server"]) == (777, "Demo")


OWN_TERMINAL = {"password": "rahasia", "server": "Demo", "path": "C:/sendiri/terminal64.exe", "dedicated": True}


class Switching(Terminal):
    """Logged in to another account until somebody logs in properly."""

    def initialize(self, *args, **kwargs):
        if "login" in kwargs:
            self.account = {**self.account, "login": kwargs["login"]}
        return super().initialize(*args, **kwargs)


def test_dedicated_terminal_may_change_the_account():
    api = Switching()
    api.account = {**api.account, "login": 1}
    b = broker(api, **OWN_TERMINAL)
    assert b.account().login == 777
    assert [("login" in kwargs, place) for place, kwargs in api.initialized] == [
        (False, ("C:/sendiri/terminal64.exe",)),
        (True, ("C:/sendiri/terminal64.exe",)),
    ]


@pytest.mark.parametrize(
    ("positions", "options", "words"),
    [
        ([position()], OWN_TERMINAL, "masih punya posisi terbuka"),
        ([], {**OWN_TERMINAL, "path": None}, "sedang login ke akun"),
        ([], {**OWN_TERMINAL, "dedicated": False}, "sedang login ke akun"),
    ],
)
def test_account_in_use_is_never_replaced(positions, options, words):
    api = Switching(open_positions=positions)
    api.account = {**api.account, "login": 1}
    with pytest.raises(SetupError, match=words):
        broker(api, **options)
    assert all("login" not in kwargs for _, kwargs in api.initialized)


def test_terminal_that_does_not_start():
    with pytest.raises(BrokerError, match="tidak bisa dibuka"):
        broker(Terminal(initialize_answers=[False], error=(-10005, "IPC timeout")))


# --- reading


def test_account_and_connection():
    api = Terminal()
    b = broker(api)
    assert (b.account().equity, b.account().demo, b.account().can_trade) == (1490.0, True, True)
    api.terminal["trade_allowed"] = False
    assert not b.account().can_trade
    api.terminal["connected"] = False
    with pytest.raises(BrokerError):
        b.account()


def test_unfinished_bar_is_left_out():
    start = NOW - NOW % 900
    rates = [Row(time=start + 900 * i, open=1, high=2, low=1, close=2, spread=5) for i in range(-3, 1)]
    bars = broker(Terminal(rates=rates)).bars("BTCUSD", 2)
    assert [b.time for b in bars] == [start - 1800, start - 900]


def test_missing_bars_are_an_error_not_an_empty_list():
    with pytest.raises(BrokerError):
        broker(Terminal(rates=None, error=(-1, "fail"))).bars("BTCUSD", 2)


def test_minutes_carry_the_spread():
    rates = [Row(time=NOW + 60 * i, open=1, high=2, low=1, close=2, spread=640) for i in range(3)]
    minutes = broker(Terminal(rates=rates)).minutes("BTCUSD", NOW, NOW + 120)
    assert len(minutes) == 2
    assert list(minutes.spread) == pytest.approx([6.4, 6.4])


def test_server_clock_must_be_utc():
    api = Terminal()
    b = broker(api)
    api.tick["time"] = NOW + 7200
    with pytest.raises(SetupError, match="120 menit"):
        b.quote("BTCUSD")


def test_nonsense_price():
    api = Terminal()
    b = broker(api)
    api.tick.update(bid=0.0)
    with pytest.raises(BrokerError):
        b.quote("BTCUSD")


def test_only_our_positions():
    b = broker(Terminal(open_positions=[position(), position(ticket=2, magic=777888), position(ticket=3, magic=0)]))
    (mine,) = b.positions()
    assert (mine.ticket, mine.symbol, mine.side, mine.stop) == (9001, "BTCUSD", 1, 90.0)
    assert mine.profit == pytest.approx(0.07)


def test_no_answer_about_positions_is_not_no_positions():
    b = broker(Terminal())
    b._api.open_positions, b._api.error = None, (-10004, "No IPC connection")
    with pytest.raises(BrokerError):
        b.positions()
    b._api.error = (1, "Success")
    assert b.positions() == []


def test_loss_per_lot_is_positive_for_both_sides():
    b = broker(Terminal())
    assert b.loss_per_lot("BTCUSD", 1, 100, 90) == b.loss_per_lot("BTCUSD", -1, 100, 110) == 10


# --- orders


def test_open_sends_stop_magic_and_tag():
    api = Terminal()
    result = broker(api).open(ORDER)
    (request,) = api.requests
    assert (result.status, result.ticket, result.price) == (FILLED, 9001, 101.2)
    assert (request["sl"], request["magic"], request["comment"]) == (90.0, MAGIC["B"], "sal-B-BTCUSD-1")
    assert (request["type"], request["price"], request["symbol"], request["volume"]) == (0, 101.0, "BTCUSDc", 0.02)
    assert request["type_filling"] == Terminal.ORDER_FILLING_IOC


@pytest.mark.parametrize(
    ("codes", "status", "sent"),
    [
        ([10004, 10009], FILLED, 2),  # a requote proves that nothing was filled
        ([10030, 10009], FILLED, 2),  # wrong filling mode: use the next one
        ([10004] * 5, REJECTED, 3),
        ([10019], REJECTED, 1),  # no money
        ([10012], UNKNOWN, 1),  # timeout: never send again
        ([10031], UNKNOWN, 1),
        ([None], UNKNOWN, 1),
    ],
)
def test_answers_to_an_order(codes, status, sent):
    api = Terminal(answers=list(codes))
    b = broker(api)
    api.error = (-10001, "IPC send failed")
    assert b.open(ORDER).status == status
    assert len(api.requests) == sent


def test_wrong_filling_changes_the_mode():
    api = Terminal(answers=[10030, 10009])
    broker(api).open(ORDER)
    assert [r["type_filling"] for r in api.requests] == [Terminal.ORDER_FILLING_IOC, Terminal.ORDER_FILLING_FOK]


def test_request_the_terminal_refused_was_not_sent():
    api = Terminal(answers=[None])
    b = broker(api)
    api.error = (-8, "Auto trading disabled")
    assert b.open(ORDER).status == REJECTED


def test_close_names_the_position():
    api = Terminal(open_positions=[position()])
    b = broker(api)
    assert b.close(b.positions()[0]).status == FILLED
    (request,) = api.requests
    assert (request["position"], request["type"], request["price"], request["volume"]) == (9001, 1, 100.0, 0.02)


def test_set_stop_accepts_no_change():
    api = Terminal(open_positions=[position()], answers=[10025])
    b = broker(api)
    assert b.set_stop(b.positions()[0], 95.0).status == FILLED
    assert api.requests[0]["sl"] == 95.0


# --- history


def test_outcome_adds_everything_up():
    deals = [
        deal(1, 0, 101.0, commission=-0.02),
        deal(2, 1, 110.0, volume=0.01, profit=0.09, swap=-0.01),
        deal(3, 1, 120.0, volume=0.01, profit=0.19, reason=4),
        deal(4, 0, 50.0, position_id=5),
    ]
    end = broker(Terminal(deals=deals)).outcome(9001)
    assert (end.reason, end.time, end.entry_price, end.lots) == ("stop", NOW + 3, 101.0, 0.02)
    assert end.price == pytest.approx(115)
    assert end.profit == pytest.approx(0.25)
    assert end.costs == pytest.approx(-0.03)


def test_partly_closed_is_not_closed():
    b = broker(Terminal(deals=[deal(1, 0, 101.0), deal(2, 1, 110.0, volume=0.01)]))
    assert b.outcome(9001) is None


def test_find_looks_in_positions_and_in_history():
    b = broker(Terminal(open_positions=[position(comment="x")], deals=[deal(1, 0, 101.0, comment="y")]))
    assert (b.find("x", NOW), b.find("y", NOW), b.find("z", NOW)) == (9001, 9001, None)


def test_cash_flows():
    b = broker(
        Terminal(deals=[deal(1, 0, 0, type=2, profit=500.0), deal(2, 0, 101.0), deal(3, 0, 0, type=2, profit=-50)])
    )
    assert b.cash_flows(NOW) == {1: 500.0, 3: -50}


def test_read_only_sends_nothing_at_all():
    api = Terminal(open_positions=[position()])
    b = broker(api, read_only=True)
    held = b.positions()[0]
    for result in (b.open(ORDER), b.close(held), b.set_stop(held, 95.0)):
        assert result.status == REJECTED
        assert "hanya membaca" in result.detail
    assert api.requests == []
