"""The lock on the page once it can be opened from outside: one password, then a signed cookie.

Only the hash of the password is kept. A new password also ends every session that is still open.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import secrets
import threading
import time
from collections.abc import Callable
from pathlib import Path

from sal.core import clock

LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"  # nothing that looks like something else
STAY = 30 * clock.DAY  # how long a visitor stays logged in
TRIES, PAUSE = 5, 15 * 60  # wrong passwords per visitor, and the seconds until these are forgotten
MAX_VISITORS = 1000


def new_password(path: Path) -> str:
    """Make a password, keep its hash in `path`, and return the only readable copy."""
    password = "-".join("".join(secrets.choice(LETTERS) for _ in range(4)) for _ in range(3))
    salt = secrets.token_bytes(16)
    lock = {"salt": salt, "hash": _hash(password, salt), "key": secrets.token_bytes(32)}
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.unlink(missing_ok=True)
    with open(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
        json.dump({name: value.hex() for name, value in lock.items()}, file)
    os.replace(temporary, path)
    return password


class Door:
    def __init__(self, path: Path, now: Callable[[], float] = time.time) -> None:
        self._path, self._now = path, now
        self._wrong: dict[str, list[float]] = {}  # visitor -> times of wrong passwords
        self._guard = threading.Lock()
        self._lock()  # a missing password is noticed at the start, not at the first visit

    def enter(self, visitor: str, typed: str) -> str | None:
        """A ticket for the cookie, or None when the password is wrong or this visitor has to wait."""
        with self._guard:  # a try counts before it is judged, so that many at once do not slip through
            if self._pause(visitor):
                return None
            if visitor not in self._wrong and len(self._wrong) >= MAX_VISITORS:
                self._wrong.pop(next(iter(self._wrong)))
            self._wrong.setdefault(visitor, []).append(self._now())
        lock = self._lock()
        if not hmac.compare_digest(_hash(typed, lock["salt"]), lock["hash"]):
            return None
        with self._guard:
            self._wrong.pop(visitor, None)
        expires = str(int(self._now()) + STAY)
        return f"{expires}.{_sign(expires, lock['key'])}"

    def wait(self, visitor: str) -> int:
        """Seconds until this visitor may try again, 0 when a try is allowed."""
        with self._guard:
            return self._pause(visitor)

    def _pause(self, visitor: str) -> int:
        now = self._now()
        recent = [moment for moment in self._wrong.get(visitor, []) if now - moment < PAUSE]
        if recent:
            self._wrong[visitor] = recent
        else:
            self._wrong.pop(visitor, None)
        return math.ceil(recent[-TRIES] + PAUSE - now) if len(recent) >= TRIES else 0

    def knows(self, ticket: str) -> bool:
        expires, _, signature = ticket.partition(".")
        if not (expires.isascii() and expires.isdigit() and signature.isascii()):
            return False
        return hmac.compare_digest(signature, _sign(expires, self._lock()["key"])) and int(expires) > self._now()

    def _lock(self) -> dict[str, bytes]:
        """Read again every time, so a new password works without a restart."""
        if not self._path.is_file():
            raise FileNotFoundError("Belum ada sandi untuk halaman ini. Buat dengan: sal web-password")
        saved = json.loads(self._path.read_text(encoding="utf-8"))
        return {name: bytes.fromhex(value) for name, value in saved.items()}


def _hash(password: str, salt: bytes) -> bytes:
    """Capitals, spaces and dashes do not matter, because a phone keyboard likes to add them."""
    plain = "".join(letter for letter in password.lower() if letter in LETTERS)
    return hashlib.scrypt(plain.encode(), salt=salt, n=2**14, r=8, p=1)


def _sign(text: str, key: bytes) -> str:
    return hmac.new(key, text.encode(), hashlib.sha256).hexdigest()
