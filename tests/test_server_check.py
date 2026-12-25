"""The check of the server around the bot: what it sees, when it speaks up, and when it keeps quiet."""

import json
import os
from types import SimpleNamespace

import pytest
from helpers import make_config

from sal import cli, server_check
from sal.notify.cards import server_line
from sal.notify.telegram import TelegramError

NOW = 1_798_000_000
HOUR = 3600
UNITS = ("sal-trading@live", "nginx")
PAGE = "https://203.0.113.7:80"


class Server:
    """A healthy Linux server that a test can break piece by piece."""

    def __init__(self, folder):
        self.folder = folder
        self.active, self.enabled = {}, {}  # unit -> what systemctl says, when it is not the good answer
        self.failed, self.synced = "", "yes"
        self.page = (200, NOW + 100 * HOUR)
        self.free = 0.75
        self.memory(2400)
        self.heartbeat(5)
        (folder / "backups").mkdir()
        self.backup = folder / "backups" / "journal-20261225.sqlite"
        self.backup.touch()
        os.utime(self.backup, (NOW - 7 * HOUR,) * 2)

    def memory(self, megabytes):
        text = f"MemTotal:        3801234 kB\nMemAvailable:    {megabytes * 1024} kB\nHugePages_Total:       0\n"
        (self.folder / "meminfo").write_text(text)

    def heartbeat(self, age):
        (self.folder / "heartbeat.json").write_text(json.dumps({"time": NOW - age}))

    def output(self, *command):
        match command:
            case ("systemctl", "is-active", unit):
                return self.active.get(unit, "active")
            case ("systemctl", "is-enabled", unit):
                return self.enabled.get(unit, "enabled")
            case ("systemctl", "list-units", *_):
                return self.failed
            case ("timedatectl", *_):
                return self.synced
        raise AssertionError(command)

    def visit(self, address):
        assert address == PAGE
        if isinstance(self.page, Exception):
            raise self.page
        return self.page

    def problems(self):
        found = server_check.look(self.folder, "live", UNITS, PAGE, NOW)
        assert len(found) == 9
        return {name: text for name, text in found.items() if text}


@pytest.fixture
def server(tmp_path, monkeypatch):
    server = Server(tmp_path)
    monkeypatch.setattr(server_check, "_output", server.output)
    monkeypatch.setattr(server_check, "_visit", server.visit)
    monkeypatch.setattr(server_check, "MEMINFO", tmp_path / "meminfo")
    usage = lambda _: SimpleNamespace(total=60e9, free=server.free * 60e9)  # noqa: E731
    monkeypatch.setattr(server_check.shutil, "disk_usage", usage)
    return server


def test_a_healthy_server(server):
    assert server.problems() == {}


@pytest.mark.parametrize(
    ("breakage", "name", "words"),
    [
        (lambda s: s.active.update(nginx="failed"), "layanan nginx", "Layanan nginx tidak jalan (failed)"),
        (lambda s: s.active.update(nginx=""), "layanan nginx", "tidak dikenal"),
        (lambda s: s.heartbeat(900), "kabar dari bot", "tidak memberi kabar 15 menit"),
        (lambda s: (s.folder / "heartbeat.json").unlink(), "kabar dari bot", "gagal: FileNotFoundError"),
        (
            lambda s: setattr(s, "failed", "a.service loaded failed failed A\nb.timer x"),
            "layanan gagal",
            "a.service, b",
        ),
        (lambda s: setattr(s, "free", 0.05), "disk", "sisa 3.0 GB"),
        (lambda s: s.memory(150), "memori", "sisa 150 MB"),
        (lambda s: setattr(s, "synced", "no"), "jam server", "tidak tersinkron"),
        (lambda s: os.utime(s.backup, (NOW - 48 * HOUR,) * 2), "cadangan jurnal", "48 jam lalu"),
        (lambda s: setattr(s, "page", (502, NOW + 100 * HOUR)), "halaman pantau", "menjawab 502"),
        (lambda s: setattr(s, "page", (200, NOW + 20 * HOUR)), "halaman pantau", "habis 20 jam lagi"),
        (lambda s: setattr(s, "page", ConnectionRefusedError()), "halaman pantau", "gagal: ConnectionRefusedError"),
    ],
)
def test_one_broken_thing_is_found_and_hides_nothing(server, breakage, name, words):
    breakage(server)
    problems = server.problems()
    assert list(problems) == [name]
    assert words in problems[name]


def test_what_is_switched_off_on_purpose_is_fine(server):
    server.active["sal-trading@live"], server.enabled["sal-trading@live"] = "inactive", "disabled"
    server.heartbeat(50 * HOUR)
    assert server.problems() == {}


def test_a_bot_that_never_ran_has_no_backup_to_miss(server):
    server.backup.unlink()
    assert server.problems() == {}


def test_a_problem_is_told_when_it_lasts_and_not_every_time():
    def run(text, minute):
        nonlocal known
        broken, fixed, known = server_check.news({"disk": text}, known, NOW + minute * 60)
        return broken, fixed

    known = {}
    assert run("sisa 3 GB", 0) == ([], [])  # it may be over in ten minutes
    assert run(None, 10) == ([], [])  # it was
    assert run("sisa 3 GB", 20) == ([], [])
    assert run("sisa 2 GB", 30) == (["sisa 2 GB"], [])
    assert run("sisa 2 GB", 40) == ([], [])
    assert run("sisa 1 GB", 30 + 12 * 60) == (["sisa 1 GB"], [])
    assert run(None, 40 + 12 * 60) == ([], ["sisa 1 GB"])
    assert run(None, 50 + 12 * 60) == ([], [])
    assert known == {}


def test_the_command_tells_the_owner(server, monkeypatch, capsys):
    sent, moment = [], [NOW]

    def call(method, **values):
        if sent is None:
            raise TelegramError("Telegram tidak bisa dihubungi")
        assert method == "sendMessage" and values["chat_id"] == 42
        sent.append(values["text"])

    monkeypatch.setattr(cli, "load_config", lambda _: make_config(server.folder))
    monkeypatch.setattr(cli, "load_secrets", lambda _: {"TELEGRAM_TOKEN": "x", "TELEGRAM_CHAT_ID": "42"})
    monkeypatch.setattr(cli, "make_api", lambda secrets: SimpleNamespace(call=call))
    monkeypatch.setattr(cli.time, "time", lambda: moment[0])

    def run(*options):
        code = cli.main(["server-check", "--profile", "live", "--units", *UNITS, "--page", PAGE, *options])
        moment[0] += 600
        server.heartbeat(NOW - moment[0])
        return code

    assert run() == 0 and sent == []  # without --send it only prints, and remembers nothing
    assert server_check.load(server.folder) is None
    assert "OK    layanan nginx" in capsys.readouterr().out

    assert run("--send") == 0 and "Pantauan server aktif" in sent[0] and "9 hal" in sent[0]
    assert run("--send") == 0 and len(sent) == 1
    server.active["nginx"] = "failed"
    assert run() == 1 and "GAGAL Layanan nginx" in capsys.readouterr().out
    assert run("--send") == 0 and len(sent) == 1
    messages, sent = sent, None
    assert run("--send") == 2  # Telegram is gone, so nobody knows yet
    sent = messages
    assert run("--send") == 0 and "⚠️ Layanan nginx tidak jalan (failed)" in sent[1]
    assert run("--send") == 0 and len(sent) == 2
    del server.active["nginx"]
    assert run("--send") == 0 and "✅ Sudah beres: Layanan nginx" in sent[2]
    assert run("--send") == 0 and len(sent) == 3


def test_the_bot_looks_after_the_server_check(tmp_path):
    def line(age, problems):
        server_check.save(tmp_path, NOW - age, problems)
        return server_line(server_check.load(tmp_path), NOW)

    assert server_line(server_check.load(tmp_path), NOW) == ""  # never installed
    assert line(300, {}) == "Server: semua baik"
    assert "berhenti" in line(2 * HOUR, {})
    seen_once = {"disk": {"since": NOW, "told": 0, "text": "Disk <penuh>"}}
    assert line(300, seen_once) == "Server: semua baik"
    assert line(300, {"disk": seen_once["disk"] | {"told": NOW}}) == "⚠️ Server: Disk &lt;penuh&gt;"
    (tmp_path / "server-check.json").write_text('{"time": 17')
    assert "berhenti" in server_line(server_check.load(tmp_path), NOW)
