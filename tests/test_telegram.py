"""The Telegram client against a small local server that behaves like the Bot API."""

import json
import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from sal.notify.cards import KEYBOARD, LABELS
from sal.notify.telegram import Api, Command, Telegram, TelegramError, parse_command, split_message, strip_tags

TOKEN = "123456789:" + "A" * 35  # put together here so that secret scanners stay quiet
OWNER = 42


class Server:
    def __init__(self):
        self.calls: list[tuple[str, dict | bytes]] = []
        self.answers: dict[str, list[tuple[int, dict]]] = {}
        self.updates: list[dict] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                method = self.path.rsplit("/", 1)[1]
                values = json.loads(body) if self.headers["Content-Type"] == "application/json" else body
                outer.calls.append((method, values))
                queue = outer.answers.get(method)
                status, answer = queue.pop(0) if queue else (200, {"ok": True, "result": outer.default(method, values)})
                data = json.dumps(answer).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_):
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.api = Api(TOKEN, base=f"http://127.0.0.1:{self.http.server_port}")

    def default(self, method, values):
        if method != "getUpdates":
            return {}
        offset = values.get("offset", 0)
        if offset == -1:
            return self.updates[-1:]
        found = [u for u in self.updates if u["update_id"] >= offset]
        if not found:
            time.sleep(0.05)
        return found

    def sent(self, method="sendMessage"):
        return [values for name, values in self.calls if name == method]


@pytest.fixture
def server():
    s = Server()
    yield s
    s.http.shutdown()


@pytest.fixture
def telegram(server):
    t = Telegram(server.api, OWNER, LABELS, KEYBOARD).start()
    yield t
    t.close(0)


def wait_for(condition, patience=5):
    deadline = time.monotonic() + patience
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.02)
    raise AssertionError("nothing happened in time")


def message(number, text, sender=OWNER, chat=None, kind="private"):
    return {
        "update_id": number,
        "message": {"from": {"id": sender}, "chat": {"id": chat or sender, "type": kind}, "text": text},
    }


def test_message_with_keyboard_and_with_buttons(server, telegram):
    telegram.send("<b>halo</b>")
    telegram.send("yakin?", [[("Ya", "/ya 1")]])
    wait_for(lambda: len(server.sent()) == 2)
    first, second = server.sent()
    assert (first["chat_id"], first["parse_mode"], first["text"]) == (OWNER, "HTML", "<b>halo</b>")
    assert first["reply_markup"]["keyboard"][0][0] == {"text": "📊 Status Akun"}
    assert second["reply_markup"] == {"inline_keyboard": [[{"text": "Ya", "callback_data": "/ya 1"}]]}


def test_only_the_owner_is_obeyed(server, telegram, caplog):
    wait_for(lambda: server.sent("getUpdates"))
    server.updates = [
        message(1, "/tutup", sender=666),
        message(2, "/tutup", sender=OWNER, chat=-100, kind="group"),
        message(3, "/status"),
        message(4, "💵 Daily Profit"),
        {
            "update_id": 5,
            "callback_query": {
                "id": "x",
                "from": {"id": OWNER},
                "data": "/tutup 7",
                "message": {"chat": {"id": OWNER, "type": "private"}},
            },
        },
    ]
    found = []
    wait_for(lambda: found.extend(telegram.take()) or len(found) == 3)
    assert found == [Command("status"), Command("daily_profit"), Command("tutup", "7")]
    assert server.sent("answerCallbackQuery") == [{"callback_query_id": "x"}]


def test_old_commands_are_not_executed_after_a_restart(server):
    server.updates = [message(8, "/tutup"), message(9, "/tutup")]
    t = Telegram(server.api, OWNER, LABELS, KEYBOARD).start()
    wait_for(lambda: len(server.sent("getUpdates")) >= 3)
    server.updates.append(message(10, "/status"))
    found = []
    wait_for(lambda: found.extend(t.take()) or found)
    t.close(0)
    assert found == [Command("status")]


def test_too_many_requests_is_retried(server, telegram, monkeypatch):
    waits = []
    monkeypatch.setattr(telegram._stop, "wait", lambda seconds: waits.append(seconds) and False)
    server.answers["sendMessage"] = [(429, {"ok": False, "description": "slow", "parameters": {"retry_after": 7}})]
    telegram.send("penting")
    wait_for(lambda: len(server.sent()) == 2)
    assert 7 in waits


def test_broken_html_is_sent_as_plain_text(server, telegram):
    server.answers["sendMessage"] = [(400, {"ok": False, "description": "Bad Request: can't parse entities"})]
    telegram.send("<b>a</b> &lt; b")
    wait_for(lambda: len(server.sent()) == 2)
    assert server.sent()[1]["text"] == "a < b"
    assert "parse_mode" not in server.sent()[1]


def test_file_upload(server, telegram, tmp_path):
    path = tmp_path / "trades.csv"
    path.write_text("a,b\n1,2\n")
    telegram.send_file(path, "trades.csv")
    wait_for(lambda: server.sent("sendDocument"))
    body = server.sent("sendDocument")[0]
    assert b'filename="trades.csv"' in body
    assert b"a,b" in body


def test_errors_never_show_the_token(server, caplog):
    server.http.shutdown()
    server.http.server_close()
    with pytest.raises(TelegramError) as error:
        server.api.call("getMe", patience=1)
    assert TOKEN not in str(error.value)
    assert error.value.__cause__ is None
    logging.getLogger().error("%s", error.value)
    assert TOKEN not in caplog.text


def test_nonsense_instead_of_a_token_is_refused_without_repeating_it():
    with pytest.raises(TelegramError) as caught:
        Api(f"Use this token to access the HTTP API: {TOKEN}")
    assert TOKEN not in str(caught.value)


def test_a_broken_address_does_not_show_the_token():
    with pytest.raises(TelegramError) as caught:
        Api(TOKEN, base="http://127.0.0.1/salah alamat").call("getMe")
    assert TOKEN not in str(caught.value)
    assert caught.value.__suppress_context__


@pytest.mark.parametrize(
    ("text", "command"),
    [
        ("/status", Command("status")),
        ("/Status@sal_bot", Command("status")),
        ("/tutup 12", Command("tutup", "12")),
        ("🛑 Kunci Darurat", Command("stop")),
        ("halo", Command("bantuan")),
        ("  ", None),
    ],
)
def test_parse_command(text, command):
    assert parse_command(text, LABELS) == command


def test_every_key_has_a_command():
    from sal.runtime.commands import Commands

    commands = Commands(None)
    assert {label for row in KEYBOARD for label in row} == set(LABELS)
    assert set(LABELS.values()) <= set(commands._actions)


def test_long_messages_are_split_and_keep_their_pre_block():
    text = "judul\n<pre>" + "\n".join(f"baris {i}" for i in range(1000)) + "</pre>\nakhir"
    pieces = split_message(text)
    assert len(pieces) > 1
    assert all(len(p) <= 4096 for p in pieces)
    assert all(p.count("<pre>") == p.count("</pre>") for p in pieces)
    assert strip_tags("\n".join(pieces)) == strip_tags(text)


def test_short_message_is_not_touched():
    assert split_message("a\nb") == ["a\nb"]
