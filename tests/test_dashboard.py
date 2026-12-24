"""The dashboard may only look, and only from this computer."""

import json
import threading
import urllib.error
import urllib.request

import pytest
from helpers import make_bot, ts

from sal.broker.replay import play
from sal.core import clock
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
    from dataclasses import replace

    with pytest.raises(FileNotFoundError, match="Belum ada jurnal"):
        read_state(replace(bot.config, folder=tmp_path / "kosong"), 0)
