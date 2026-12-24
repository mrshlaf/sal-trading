"""Only one bot per profile may run on a machine."""

from __future__ import annotations

import os
from pathlib import Path


class AlreadyRunning(Exception):
    pass


class SingleInstance:
    """Holds a lock on a file. The operating system releases it when the process ends, even after a crash."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._file = None

    def __enter__(self) -> SingleInstance:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        file = open(self.path, "a+", encoding="ascii")
        try:
            file.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            file.close()
            raise AlreadyRunning(f"Bot dengan profil ini sudah jalan ({self.path})") from None
        self._file = file
        return self

    def __exit__(self, *_: object) -> None:
        if self._file is None:
            return
        if os.name == "nt":
            import msvcrt

            self._file.seek(0)
            msvcrt.locking(self._file.fileno(), msvcrt.LK_UNLCK, 1)
        self._file.close()
        self._file = None
