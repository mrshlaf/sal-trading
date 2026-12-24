"""Log files: `sal.log` for everything, `error.log` for warnings and errors with their traceback.

Secrets are removed from every line before it is written.
"""

from __future__ import annotations

import logging
import re
import sys
import threading
from collections.abc import Iterable
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from sal.core.clock import JAKARTA

BOT_TOKEN = re.compile(r"\d{6,}:[A-Za-z0-9_-]{30,}")


class Redactor:
    """Replaces known secrets, and anything that looks like a Telegram token."""

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        self._secrets = sorted({s for s in secrets if s and len(s) >= 4}, key=len, reverse=True)

    def __call__(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, "***")
        return BOT_TOKEN.sub("***", text)


class _Formatter(logging.Formatter):
    def __init__(self, redact: Redactor) -> None:
        super().__init__("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
        self._redact = redact

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:
        return datetime.fromtimestamp(record.created, JAKARTA).strftime("%Y-%m-%d %H:%M:%S WIB")

    def format(self, record: logging.LogRecord) -> str:
        return self._redact(super().format(record))


def setup_logging(folder: Path, secrets: Iterable[str] = (), console: bool = True) -> Redactor:
    folder.mkdir(parents=True, exist_ok=True)
    redact = Redactor(secrets)
    formatter = _Formatter(redact)
    everything = RotatingFileHandler(folder / "sal.log", maxBytes=5_000_000, backupCount=5, encoding="utf-8")
    errors = RotatingFileHandler(folder / "error.log", maxBytes=1_000_000, backupCount=5, encoding="utf-8", delay=True)
    errors.setLevel(logging.WARNING)
    handlers: list[logging.Handler] = [everything, errors]
    if console:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # old Windows consoles
        handlers.append(logging.StreamHandler(sys.stdout))
    root = logging.getLogger()
    for old in list(root.handlers):
        root.removeHandler(old)
        old.close()
    root.setLevel(logging.INFO)
    for handler in handlers:
        handler.setFormatter(formatter)
        root.addHandler(handler)

    log = logging.getLogger("sal")

    def crash(kind, error, trace) -> None:
        if issubclass(kind, KeyboardInterrupt):
            return
        log.critical("Program berhenti karena error yang tidak tertangani", exc_info=(kind, error, trace))

    sys.excepthook = crash
    threading.excepthook = lambda args: crash(args.exc_type, args.exc_value, args.exc_traceback)
    return redact


def last_errors(folder: Path, count: int = 8) -> list[str]:
    """The latest entries of error.log, one string per entry including its traceback."""
    path = folder / "error.log"
    if not path.is_file():
        return []
    entries: list[str] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d WIB ", line) or not entries:
            entries.append(line)
        else:
            entries[-1] += "\n" + line
    return entries[-count:]


def archive_errors(folder: Path) -> Path | None:
    """Start a new error.log. The old one is kept under another name, never deleted."""
    path = folder / "error.log"
    if not path.is_file() or path.stat().st_size == 0:
        return None
    target = folder / f"error-{datetime.now(JAKARTA):%Y%m%d-%H%M%S}.log"
    for handler in logging.getLogger().handlers:
        if isinstance(handler, RotatingFileHandler) and Path(handler.baseFilename) == path.resolve():
            handler.acquire()
            try:
                handler.close()  # Windows cannot rename a file that is open; the handler opens a new one itself
                path.rename(target)
            finally:
                handler.release()
            return target
    path.rename(target)
    return target
