"""Looks after the server the bot runs on, and has something to say only when something changes.

deploy/sal-server-check@.timer starts it every ten minutes, apart from the bot, so it also works when the bot hangs.
It only reads. Restarting is the work of systemd and of deploy/watchdog.sh. Linux only.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import ssl
import subprocess
from collections.abc import Iterable
from pathlib import Path
from urllib.parse import urlsplit

HOUR = 3600
SILENT_BOT = 600  # seconds. The watchdog restarts a silent bot after 300, so by now that did not help
CERTIFICATE_LEFT = 36 * HOUR  # it lives six days and should have been renewed long before
DISK_FREE = 0.10
MEMORY_FREE = 200  # MB
BACKUP_AGE = 30 * HOUR  # the bot makes one every morning
LASTING = 240  # seconds. A problem has to be there in two runs before it is worth a message
REPEAT = 12 * HOUR
MEMINFO = Path("/proc/meminfo")


def look(folder: Path, profile: str, units: Iterable[str], page: str | None, now: float) -> dict[str, str | None]:
    """Name of every check, with a sentence about the problem or None when all is well."""
    checks = {f"layanan {unit}": lambda unit=unit: _unit(unit) for unit in units}
    checks |= {
        "kabar dari bot": lambda: _bot(folder, profile, now),
        "layanan gagal": _failed_units,
        "disk": lambda: _disk(folder),
        "memori": _memory,
        "jam server": _clock,
        "cadangan jurnal": lambda: _backup(folder, now),
    }
    if page:
        checks["halaman pantau"] = lambda: _page(page, now)
    found: dict[str, str | None] = {}
    for name, work in checks.items():
        try:
            found[name] = work()
        except Exception as error:  # a check that breaks is news too, and must not hide the others
            found[name] = f"Pemeriksaan {name} gagal: {type(error).__name__}: {error}"
    return found


def news(found: dict[str, str | None], known: dict[str, dict], now: float) -> tuple[list[str], list[str], dict]:
    """New problems, solved problems, and what to remember for the next run.

    A problem is told once it has been there for two runs, and again every twelve hours while it lasts.
    """
    broken, fixed, after = [], [], {}
    for name, text in found.items():
        before = known.get(name)
        if text is None:
            if before and before["told"]:
                fixed.append(before["text"])
            continue
        entry = {"since": before["since"] if before else now, "told": before["told"] if before else 0, "text": text}
        if now - entry["since"] >= LASTING and now - entry["told"] >= REPEAT:
            broken.append(text)
            entry["told"] = now
        after[name] = entry
    return broken, fixed, after


def load(folder: Path) -> dict | None:
    """The time and the problems of the previous run. None when there never was one."""
    try:
        return json.loads(_memory_file(folder).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except ValueError:  # half a file after a power cut
        return {"time": 0, "problems": {}}


def save(folder: Path, now: float, problems: dict[str, dict]) -> None:
    path = _memory_file(folder)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"time": now, "problems": problems}, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)


def _memory_file(folder: Path) -> Path:
    return folder / "server-check.json"


# --- the checks


def _output(*command: str) -> str:
    return subprocess.run(command, capture_output=True, text=True, timeout=30).stdout.strip()


def _switched_off(unit: str) -> bool:
    """Someone turned it off on purpose, so its silence is not a problem."""
    return _output("systemctl", "is-enabled", unit) in ("disabled", "masked")


def _unit(unit: str) -> str | None:
    state = _output("systemctl", "is-active", unit)
    if state == "active" or _switched_off(unit):
        return None
    return f"Layanan {unit} tidak jalan ({state or 'tidak dikenal'})"


def _failed_units() -> str | None:
    rows = _output("systemctl", "list-units", "--state=failed", "--no-legend", "--plain").splitlines()
    names = [row.split()[0] for row in rows if row.strip()]
    return f"Layanan gagal di server: {', '.join(names)}" if names else None


def _bot(folder: Path, profile: str, now: float) -> str | None:
    if _switched_off(f"sal-trading@{profile}"):
        return None
    age = now - json.loads((folder / "heartbeat.json").read_text(encoding="utf-8"))["time"]
    return f"Bot tidak memberi kabar {age / 60:.0f} menit. SL tetap aktif di broker" if age > SILENT_BOT else None


def _disk(folder: Path) -> str | None:
    usage = shutil.disk_usage(folder)
    return f"Disk hampir penuh, sisa {usage.free / 1e9:.1f} GB" if usage.free < DISK_FREE * usage.total else None


def _memory() -> str | None:
    rows = dict(line.split(":", 1) for line in MEMINFO.read_text().splitlines() if ":" in line)
    free = int(rows["MemAvailable"].split()[0]) / 1024
    return f"Memori server hampir habis, sisa {free:.0f} MB" if free < MEMORY_FREE else None


def _clock() -> str | None:
    if _output("timedatectl", "show", "--property=NTPSynchronized", "--value") == "yes":
        return None
    return "Jam server tidak tersinkron, waktu entry dan jam tutup bisa meleset"


def _backup(folder: Path, now: float) -> str | None:
    times = [file.stat().st_mtime for file in (folder / "backups").glob("journal-*.sqlite")]
    if not times or now - max(times) <= BACKUP_AGE:
        return None
    return f"Cadangan jurnal terakhir sudah {(now - max(times)) / HOUR:.0f} jam lalu"


def _page(address: str, now: float) -> str | None:
    status, expires = _visit(address)
    if status != 200:
        return f"Halaman pantau menjawab {status}, seharusnya 200"
    left = expires - now
    return f"Sertifikat halaman pantau habis {left / HOUR:.0f} jam lagi" if left < CERTIFICATE_LEFT else None


def _visit(address: str) -> tuple[int, float]:
    """Open the login page through nginx on this server, with the same certificate check a phone does."""
    part = urlsplit(address)
    context = ssl.create_default_context()
    with (
        socket.create_connection(("127.0.0.1", part.port or 443), timeout=20) as plain,
        context.wrap_socket(plain, server_hostname=part.hostname) as secure,
    ):
        expires = ssl.cert_time_to_seconds(secure.getpeercert()["notAfter"])
        secure.sendall(f"GET /masuk HTTP/1.1\r\nHost: {part.netloc}\r\nConnection: close\r\n\r\n".encode())
        first_line = secure.makefile("rb").readline().split()
    return int(first_line[1]), expires
