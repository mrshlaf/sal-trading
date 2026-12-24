"""The dashboard may only look. From this computer it is open, from outside it needs the password."""

import base64
import hashlib
import http.client
import json
import threading
import urllib.error
import urllib.request
from dataclasses import replace

import pytest
from helpers import make_bot, ts

from sal.broker.replay import play
from sal.config import Ai
from sal.core import clock
from sal.dashboard.door import PAUSE, STAY, TRIES, Door, new_password
from sal.dashboard.server import make_server, read_state


@pytest.fixture(scope="module")
def bot(tmp_path_factory):
    start = ts(2026, 11, 3)
    bot, broker, _ = make_bot(tmp_path_factory.mktemp("dash"), start)
    play(bot.step, broker, start, start + 3 * clock.DAY)
    return bot


@pytest.fixture
def url(bot):
    server = make_server(bot.config, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def get(url, **headers):
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=5) as answer:
        return answer.read().decode()


def test_state_agrees_with_the_journal(bot):
    state = read_state(bot.config, int(bot.now_from()))
    closed = bot.journal.closed()
    assert sum(d["trades"] for d in state["days"]) == len(closed)
    assert sum(d["r"] for d in state["days"]) == pytest.approx(sum(t.r for t in closed))
    assert state["curve"][-1]["equity"] == pytest.approx(bot.account.equity, rel=0.01)
    assert json.loads(json.dumps(state)) == state
    assert state["total"]["trades"] == len(closed)
    assert state["total"]["profit"] == pytest.approx(sum(t.profit for t in closed))
    assert state["ai"] is None  # this profile has no AI


def test_state_shows_what_the_running_bot_knows(bot):
    now = int(bot.now_from())
    beat = json.loads((bot.config.folder / "heartbeat.json").read_text(encoding="utf-8"))
    state = read_state(bot.config, now)
    assert state["today"] == beat["today"] and state["day_change"] == beat["day_change"]
    assert [e["text"][0] for e in state["waiting"]["BTCUSD"]["engines"]] == ["A", "B", "C"]
    tomorrow = read_state(bot.config, now + clock.DAY)
    assert tomorrow["today"] is None  # yesterday's result is not today's


def test_open_positions_show_their_floating_result(tmp_path):
    now = ts(2026, 11, 3)
    bot, broker, _ = make_bot(tmp_path, now)
    while not bot.journal.active():
        play(bot.step, broker, now, now + clock.HOUR)
        now += clock.HOUR
    beat = json.loads((tmp_path / "heartbeat.json").read_text(encoding="utf-8"))
    for trade, shown in zip(bot.journal.active(), read_state(bot.config, now)["open"], strict=True):
        assert shown["floating"] == beat["floating"][trade.tag] != 0


def test_state_shows_the_opinion_of_the_ai(bot):
    now = int(bot.now_from())
    signals = bot.journal.signals(now - clock.DAY, now)[-3:]
    assert len(signals) == 3
    values = {"time": now, "confidence": 0.8, "cost": 1.0, "seconds": 1.0, "model": "m"}
    for signal, approve, reason in zip(signals, (1, 0, None), ("rapi", "sudah jauh", "timeout"), strict=True):
        bot.journal.save_verdict(signal["id"], approve=approve, reason=reason, **values)
    bot.journal.set("ai_spent", [now // clock.DAY, 7.0])
    state = read_state(replace(bot.config, ai=Ai(enabled=True)), now)
    assert [s["ai"] for s in state["signals"][:3]] == [
        *("AI tidak menjawab: timeout", "AI menolak: sudah jauh", "AI setuju: rapi")
    ]
    assert state["ai"]["spent"] == 7.0 and state["ai"]["limit"] == 200
    assert state["ai"]["yes"] + state["ai"]["no"] + state["ai"]["silent"] <= 3
    later = read_state(replace(bot.config, ai=Ai(enabled=True)), now + 2 * clock.DAY)
    assert later["ai"] == {"yes": 0, "no": 0, "silent": 0, "spent": 0.0, "limit": 200}


def test_page_and_data(url):
    assert "sal-trading" in get(url + "/")
    assert json.loads(get(url + "/api/state"))["label"] == "DEMO"


def test_other_paths_and_other_hosts_are_refused(url):
    for path, headers, code in (("/../journal.sqlite", {}, 404), ("/api/state", {"Host": "jahat.example"}, 403)):
        with pytest.raises(urllib.error.HTTPError) as error:
            get(url + path, **headers)
        assert error.value.code == code


def test_nothing_can_be_changed(url):
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(urllib.request.Request(url + "/api/state", data=b"{}"), timeout=5)
    assert error.value.code == 501


def test_no_journal_is_explained(bot, tmp_path):
    with pytest.raises(FileNotFoundError, match="Belum ada jurnal"):
        read_state(replace(bot.config, folder=tmp_path / "kosong"), 0)


# --- the lock


@pytest.fixture
def locked(bot, tmp_path):
    password = new_password(tmp_path / "web.json")
    server = make_server(bot.config, 0, Door(tmp_path / "web.json"))
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def ask(method, path, body=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
        names = {name.replace("_", "-"): value for name, value in headers.items()}
        connection.request(method, path, body, names)
        answer = connection.getresponse()
        text = answer.read().decode()
        connection.close()
        return answer, text

    yield ask, password, tmp_path / "web.json"
    server.shutdown()
    server.server_close()


def log_in(ask, password, **headers):
    answer, text = ask("POST", "/masuk", f"sandi={password}", **headers)
    return answer.status, (answer.getheader("Set-Cookie") or "").partition(";")[0], text


def test_without_the_password_nothing_is_shown(locked):
    ask, _, _ = locked
    for path in ("/", "/apa-saja", "/index.html"):
        answer, text = ask("GET", path)
        assert (answer.status, answer.getheader("Location"), text) == (303, "/masuk", "")
    answer, text = ask("GET", "/api/state")
    assert answer.status == 401 and json.loads(text) == {"problem": "Belum masuk"}
    answer, text = ask("GET", "/masuk")
    assert answer.status == 200 and 'type="password"' in text


def test_the_password_opens_the_page(locked):
    ask, password, _ = locked
    answer, _ = ask("POST", "/masuk", f"sandi={password}")
    assert (answer.status, answer.getheader("Location")) == (303, "/")
    cookie = answer.getheader("Set-Cookie")
    for word in ("__Host-sal=", "Secure", "HttpOnly", "SameSite=Lax", "Path=/", f"Max-Age={STAY}"):
        assert word in cookie
    ticket = cookie.partition(";")[0]
    answer, text = ask("GET", "/", Cookie=ticket, Host="203.0.113.7")  # any host name, nginx passes it on
    assert answer.status == 200 and "Yang ditunggu bot" in text
    answer, text = ask("GET", "/api/state", Cookie=ticket)
    assert json.loads(text)["login"] is True


def test_only_the_script_of_the_page_may_run(locked):
    ask, password, _ = locked
    _, ticket, _ = log_in(ask, password)
    answer, text = ask("GET", "/", Cookie=ticket)
    script = text.partition("<script>")[2].partition("</script>")[0]
    allowed = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    assert f"script-src 'sha256-{allowed}'" in answer.getheader("Content-Security-Policy")


def test_a_phone_may_change_capitals_and_dashes(locked):
    ask, password, _ = locked
    assert log_in(ask, password.upper().replace("-", "+"))[0] == 303


@pytest.mark.parametrize(
    "cookie", ["", "__Host-sal=", "__Host-sal=9999999999.abc", "__Host-sal=x.y.z", "a=b; ;=", "é=1"]
)
def test_made_up_cookies_are_refused(locked, cookie):
    ask, _, _ = locked
    assert ask("GET", "/api/state", Cookie=cookie.encode("latin-1"))[0].status == 401


def test_wrong_passwords_close_the_door_for_that_visitor_only(locked):
    ask, password, _ = locked
    for _ in range(TRIES - 1):
        status, cookie, text = log_in(ask, "salah", X_Real_IP="198.51.100.1")
        assert (status, cookie) == (403, "") and "Sandi salah" in text
    assert log_in(ask, "salah", X_Real_IP="198.51.100.1")[0] == 429
    status, cookie, text = log_in(ask, password, X_Real_IP="198.51.100.1")
    assert (status, cookie) == (429, "") and "15 menit" in text
    assert log_in(ask, password, X_Real_IP="198.51.100.2")[0] == 303


def test_log_out(locked):
    ask, password, _ = locked
    _, ticket, _ = log_in(ask, password)
    answer, _ = ask("POST", "/keluar", "", Cookie=ticket, Content_Length="0")
    assert answer.getheader("Location") == "/masuk" and "Max-Age=0" in answer.getheader("Set-Cookie")


def test_logged_in_visitors_cannot_change_anything_either(locked):
    ask, password, _ = locked
    _, ticket, _ = log_in(ask, password)
    assert ask("POST", "/api/state", "{}", Cookie=ticket)[0].status == 501
    assert ask("POST", "/masuk", "x" * 2000)[0].status == 413
    assert ask("DELETE", "/", Cookie=ticket)[0].status == 501


def test_door_remembers_time_and_new_passwords(tmp_path):
    path, now = tmp_path / "web.json", [1_000_000.0]
    password = new_password(path)
    assert password not in path.read_text(encoding="utf-8")
    door = Door(path, lambda: now[0])
    ticket = door.enter("a", password)
    assert door.knows(ticket)
    expires, _, signature = ticket.partition(".")
    assert not door.knows(f"{int(expires) + 1}.{signature}")  # a longer stay needs a new signature
    now[0] += STAY
    assert not door.knows(ticket)

    for _ in range(TRIES):
        assert door.enter("a", "salah") is None
    assert door.enter("a", password) is None and 0 < door.wait("a") <= PAUSE + 1
    now[0] += PAUSE
    assert door.wait("a") == 0
    ticket = door.enter("a", password)
    assert door.knows(ticket)

    second = new_password(path)  # works without a restart, and ends the old sessions
    assert not door.knows(ticket)
    assert door.enter("a", password) is None
    assert door.knows(door.enter("a", second))


def test_no_password_yet_is_explained(tmp_path):
    with pytest.raises(FileNotFoundError, match="sal web-password"):
        Door(tmp_path / "web.json")
