"""Telegram without extra packages: one thread reads, one thread sends, the bot itself never waits for either."""

from __future__ import annotations

import http.client
import json
import logging
import os
import queue
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

log = logging.getLogger("sal.telegram")

LIMIT = 4096  # characters Telegram accepts in one message
TOKEN = re.compile(r"(?<!\d)\d{6,}:[A-Za-z0-9_-]{30,}")
Buttons = list[list[tuple[str, str]]]  # rows of (label, command)


@dataclass(frozen=True, slots=True)
class Command:
    name: str
    argument: str = ""


class Messenger(Protocol):
    def send(self, text: str, buttons: Buttons | None = None) -> None: ...
    def send_file(self, path: Path, caption: str) -> None: ...
    def take(self) -> list[Command]: ...
    def close(self) -> None: ...


class ConsoleMessenger:
    """Used until Telegram is configured. Messages go to the log."""

    def __init__(self) -> None:
        self._log = logging.getLogger("sal.pesan")

    def send(self, text: str, buttons: Buttons | None = None) -> None:
        self._log.info(strip_tags(text).replace("\n", " | "))

    def send_file(self, path: Path, caption: str) -> None:
        self._log.info("%s: %s", caption, path)

    def take(self) -> list[Command]:
        return []

    def close(self) -> None:
        pass


class TelegramError(Exception):
    def __init__(self, message: str, code: int = 0, retry_after: int = 0) -> None:
        super().__init__(message)
        self.code, self.retry_after = code, retry_after


def find_token(text: str) -> str | None:
    """The token inside a text. People tend to paste the whole message of @BotFather."""
    match = TOKEN.search(text)
    return match.group() if match else None


def tls_context(bundle: str | None = None) -> ssl.SSLContext:
    """Verify certificates with the system's own store, or with a CA file when a proxy or antivirus needs one."""
    if bundle:
        return ssl.create_default_context(cafile=bundle)
    if sys.platform == "win32" and not _on_wine():
        try:
            import truststore

            return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        except ImportError:
            pass
    context = ssl.create_default_context()
    if not context.cert_store_stats()["x509_ca"]:
        for candidate in ("Z:\\etc\\ssl\\certs\\ca-certificates.crt", "/etc/ssl/certs/ca-certificates.crt"):
            if os.path.isfile(candidate):  # Wine can read the Linux certificates through drive Z
                context.load_verify_locations(cafile=candidate)
                break
    return context


def _on_wine() -> bool:
    import ctypes

    return hasattr(ctypes.WinDLL("ntdll"), "wine_get_version")


class Api:
    """The few Bot API calls we need."""

    def __init__(self, token: str, bundle: str | None = None, base: str = "https://api.telegram.org") -> None:
        if not TOKEN.fullmatch(token):
            raise TelegramError("token tidak dikenal, bentuknya seperti 123456789:AAE...")
        self._url = f"{base}/bot{token}"
        self._context = tls_context(bundle) if base.startswith("https") else None

    def call(self, method: str, patience: float = 20, **values: Any) -> Any:
        """`patience` is how long to wait for the network; everything else goes to Telegram."""
        return self._post(method, json.dumps(values).encode(), "application/json", patience)

    def upload(self, method: str, field: str, path: Path, patience: float = 60, **values: Any) -> Any:
        boundary = uuid.uuid4().hex
        parts = [
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
            for name, value in values.items()
        ]
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; filename="{path.name}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n".encode()
            + path.read_bytes()
            + f"\r\n--{boundary}--\r\n".encode()
        )
        return self._post(method, b"".join(parts), f"multipart/form-data; boundary={boundary}", patience)

    def _post(self, method: str, body: bytes, kind: str, patience: float) -> Any:
        request = urllib.request.Request(f"{self._url}/{method}", data=body, headers={"Content-Type": kind})
        try:
            with urllib.request.urlopen(request, timeout=patience, context=self._context) as response:
                answer = json.load(response)
        except urllib.error.HTTPError as error:
            try:
                answer = json.load(error)
            except ValueError:
                answer = {}
            retry = int((answer.get("parameters") or {}).get("retry_after") or 0)
            raise TelegramError(answer.get("description") or f"HTTP {error.code}", error.code, retry) from None
        except (OSError, ValueError, http.client.HTTPException) as error:
            # The text of these exceptions can contain the URL, and with it the token.
            raise TelegramError(f"jaringan: {type(error).__name__}") from None
        if not answer.get("ok"):
            raise TelegramError(answer.get("description", "jawaban tidak dikenal"))
        return answer["result"]


class Telegram:
    """Messages to and commands from one person. Everybody else is ignored."""

    def __init__(self, api: Api, owner: int, labels: dict[str, str], keyboard: list[list[str]]) -> None:
        self._api, self._owner = api, owner
        self._labels = labels  # text of a keyboard button -> command name
        self._keyboard = {"keyboard": [[{"text": t} for t in row] for row in keyboard], "resize_keyboard": True}
        self._out: queue.Queue = queue.Queue(maxsize=500)
        self._in: queue.Queue[Command] = queue.Queue()
        self._stop = threading.Event()
        self._offset: int | None = None
        self._threads = [
            threading.Thread(target=self._send_loop, name="telegram-kirim", daemon=True),
            threading.Thread(target=self._read_loop, name="telegram-baca", daemon=True),
        ]

    def show_menu(self, menu: dict[str, str]) -> None:
        """The list Telegram shows when the owner types "/"."""
        commands = [{"command": name, "description": text} for name, text in menu.items()]
        self._put(("setMyCommands", None, {"commands": commands}))

    def start(self) -> Telegram:
        for thread in self._threads:
            thread.start()
        return self

    # --- used by the bot

    def send(self, text: str, buttons: Buttons | None = None) -> None:
        pieces = split_message(text)
        for i, piece in enumerate(pieces):
            values: dict[str, Any] = {"chat_id": self._owner, "text": piece, "parse_mode": "HTML"}
            values["link_preview_options"] = {"is_disabled": True}
            if i == len(pieces) - 1:
                values["reply_markup"] = _inline(buttons) if buttons else self._keyboard
            self._put(("sendMessage", None, values))

    def send_file(self, path: Path, caption: str) -> None:
        self._put(("sendDocument", path, {"chat_id": self._owner, "caption": caption}))

    def take(self) -> list[Command]:
        found = []
        while True:
            try:
                found.append(self._in.get_nowait())
            except queue.Empty:
                return found

    def close(self, wait: float = 5.0) -> None:
        """Give waiting messages a moment to leave, then stop."""
        deadline = time.monotonic() + wait
        while self._out.unfinished_tasks and time.monotonic() < deadline:
            time.sleep(0.05)
        self._stop.set()

    def _put(self, item: tuple) -> None:
        try:
            self._out.put_nowait(item)
        except queue.Full:
            log.error("Antrean Telegram penuh, satu pesan dibuang")

    # --- threads

    def _send_loop(self) -> None:
        while not self._stop.is_set():
            try:
                method, path, values = self._out.get(timeout=1)
            except queue.Empty:
                continue
            try:
                self._deliver(method, path, values)
            except Exception:
                log.exception("Pesan Telegram gagal dikirim")
            finally:
                self._out.task_done()

    def _deliver(self, method: str, path: Path | None, values: dict) -> None:
        delay = 2.0
        for _ in range(8):
            try:
                if path is None:
                    self._api.call(method, **values)
                else:
                    self._api.upload(method, "document", path, **values)
                return
            except TelegramError as error:
                if error.code == 400 and "parse" in str(error) and "parse_mode" in values:
                    values = {k: v for k, v in values.items() if k != "parse_mode"}
                    values["text"] = strip_tags(values["text"])
                    continue
                if 400 <= error.code < 500 and error.code != 429:
                    log.error("Telegram menolak pesan: %s", error)
                    return
                if self._stop.wait(max(delay, error.retry_after)):
                    return
                delay = min(delay * 2, 60)
        log.error("Pesan Telegram dibuang setelah 8 kali gagal")

    def _read_loop(self) -> None:
        delay, warned = 2.0, False
        while not self._stop.is_set():
            try:
                self._read_once()
                delay, warned = 2.0, False
            except TelegramError as error:
                if not warned:
                    hint = " (token ini sedang dipakai program lain)" if error.code == 409 else ""
                    log.warning("Telegram tidak bisa dibaca: %s%s", error, hint)
                    warned = True
                self._stop.wait(max(delay, error.retry_after))
                delay = min(delay * 2, 60)
            except Exception:
                log.exception("Pembaca Telegram bermasalah")
                self._stop.wait(10)

    def _read_once(self, wait: int = 25) -> None:
        kinds = ["message", "callback_query"]
        if self._offset is None:  # commands sent while the bot was off are not executed now
            old = self._api.call("getUpdates", offset=-1, allowed_updates=kinds)
            self._offset = old[-1]["update_id"] + 1 if old else 0
        updates = self._api.call(
            "getUpdates", patience=wait + 10, timeout=wait, offset=self._offset, allowed_updates=kinds
        )
        for update in updates:
            self._offset = update["update_id"] + 1
            command = self._understand(update)
            if command:
                self._in.put(command)

    def _understand(self, update: dict) -> Command | None:
        press = update.get("callback_query")
        message = press.get("message") if press else update.get("message")
        sender = (press or message or {}).get("from", {}).get("id")
        chat = (message or {}).get("chat", {})
        if sender != self._owner or chat.get("id") != self._owner or chat.get("type") != "private":
            log.warning("Pesan Telegram dari orang lain diabaikan")
            return None
        if press:
            try:
                self._api.call("answerCallbackQuery", callback_query_id=press["id"])
            except TelegramError as error:
                log.info("Tombol tidak bisa dijawab: %s", error)
        text = (press.get("data") if press else message.get("text")) or ""
        return parse_command(text, self._labels)


def parse_command(text: str, labels: dict[str, str]) -> Command | None:
    text = text.strip()
    if text in labels:
        return Command(labels[text])
    if not text:
        return None
    name, _, argument = text.partition(" ")
    if name.startswith("/"):
        return Command(name[1:].split("@")[0].lower(), argument.strip())
    return Command("bantuan")


def _inline(buttons: Buttons) -> dict:
    return {"inline_keyboard": [[{"text": label, "callback_data": data} for label, data in row] for row in buttons]}


def split_message(text: str, limit: int = LIMIT) -> list[str]:
    """Cut at line ends. A <pre> block that is cut gets closed and opened again."""
    if len(text) <= limit:
        return [text]
    pieces, current, inside = [], "", False
    for line in text.split("\n"):
        line = line[: limit - 60]
        extra = len("\n</pre>") if inside else 0
        if current and len(current) + 1 + len(line) + extra > limit - 10:
            pieces.append(current + ("</pre>" if inside else ""))
            current = "<pre>" if inside else ""
        current += ("\n" if current and current != "<pre>" else "") + line
        inside = current.count("<pre>") > current.count("</pre>")
    return [*pieces, current]


def strip_tags(text: str) -> str:
    import html

    return html.unescape(re.sub(r"</?(b|i|u|s|code|pre|a|blockquote)(\s[^>]*)?>", "", text))
