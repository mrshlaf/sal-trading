"""Shared pieces for the tests: recorded messages, a ready-made config and a bot on recorded prices."""

from __future__ import annotations

import functools
from datetime import UTC, datetime
from pathlib import Path

from sal.broker.replay import ReplayBroker
from sal.config import Config, parse_config
from sal.data.minutes import Minutes
from sal.notify.telegram import Command
from sal.runtime.bot import Bot
from sal.runtime.journal import Journal

DATA = Path(__file__).parent / "data"
SPREAD_BPS = 1.358


def ts(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> int:
    return int(datetime(year, month, day, hour, minute, tzinfo=UTC).timestamp())


@functools.cache
def btc_minutes() -> Minutes:
    """Bitcoin, 20 September to 30 November 2026."""
    return Minutes.read(DATA / "btc-2026-09-20.csv.gz")


class Inbox:
    """A messenger that remembers what was said and lets a test press buttons."""

    def __init__(self) -> None:
        self.texts: list[str] = []
        self.buttons: list = []
        self.files: list[Path] = []
        self._commands: list[Command] = []

    def send(self, text: str, buttons=None) -> None:
        self.texts.append(text)
        self.buttons.append(buttons)

    def send_file(self, path: Path, caption: str) -> None:
        self.files.append(path)

    def press(self, text: str) -> None:
        name, _, argument = text.lstrip("/").partition(" ")
        self._commands.append(Command(name, argument))

    def take(self) -> list[Command]:
        commands, self._commands = self._commands, []
        return commands

    def close(self) -> None:
        pass

    def containing(self, words: str) -> list[str]:
        return [text for text in self.texts if words in text]


def make_config(folder: Path, engines: dict[str, str] | None = None, **risk: float) -> Config:
    data = {
        "account": "demo",
        "symbols": {"BTCUSD": engines or {"A": "trade", "B": "trade", "C": "trade"}},
        "risk": {"max_open_risk_pct": 5, "daily_loss_pct": 5, "max_drawdown_pct": 30, **risk},
    }
    return parse_config("test", data, folder)


def make_bot(
    folder: Path, start: int, broker: ReplayBroker | None = None, **options
) -> tuple[Bot, ReplayBroker, Inbox]:
    config = options.pop("config", None) or make_config(folder, **options)
    broker = broker or ReplayBroker({"BTCUSD": btc_minutes()}, start, balance=100_000, spread_bps=SPREAD_BPS)
    inbox = Inbox()
    bot = Bot(config, broker, Journal(folder / "journal.sqlite", durable=False), inbox, clock_now=lambda: broker.now)
    return bot, broker, inbox
