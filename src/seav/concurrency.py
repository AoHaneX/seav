"""Several programs on the same workspace: a short write lock, a revision stamp, a small journal (no Qt).

The window keeps the workspace in memory for a whole session while the local API (`seav --api`) may change the files
at any time. Three small tools keep them honest:

* `WriteLock`: held only while a program reads-modifies-writes the files (a few milliseconds, never while a person
  edits), so two writers cannot both start from the same state. The window's own session lock (`.seav.lock`) is
  something else and does not keep the API out.
* `revision`: a stamp of the data files. A program that remembers the stamp it started from knows that someone else
  wrote since (the window then reloads, or asks, instead of overwriting).
* `journal` / `journal_tail`: one line per change made through the API, so that the window and the person can see what
  an assistant did. Append only, short: the oldest lines are dropped past a size.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any

try:  # Windows
    import msvcrt  # type: ignore[import-not-found,unused-ignore]
except ImportError:  # pragma: no cover - other systems
    msvcrt = None  # type: ignore[assignment,unused-ignore]
    import fcntl

LOCK_NAME = ".seav-write.lock"
JOURNAL_NAME = "journal-api.jsonl"
JOURNAL_MAX_BYTES = 512 * 1024
JOURNAL_KEEP_LINES = 400
SESSION_LOCK = ".seav.lock"  # the window's QLockFile: pid, application, host (one per line)


class LockTimeout(OSError):
    """The write lock stayed taken: another program is saving (the message is French)."""


class WriteLock:
    """`with WriteLock(root):` takes the write lock of a workspace, waiting up to `timeout` seconds.

    Not re-entrant (taking it twice in one process waits for itself): hold it around one read-modify-write only.
    """

    def __init__(self, root: Path, timeout: float = 15.0) -> None:
        self.path = Path(root) / LOCK_NAME
        self.timeout = timeout
        self._file: Any = None

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(self.path, "a+b")  # noqa: SIM115 - kept open for as long as the lock is held
        end = time.monotonic() + self.timeout
        while True:
            try:
                handle.seek(0)
                if msvcrt is not None:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:  # pragma: no cover - other systems
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= end:
                    handle.close()
                    raise LockTimeout(
                        "Un autre programme est en train d’enregistrer les données de SeaV. Réessayez dans un instant."
                    ) from None
                time.sleep(0.05)
        self._file = handle

    def release(self) -> None:
        handle, self._file = self._file, None
        if handle is None:
            return
        try:
            handle.seek(0)
            if msvcrt is not None:
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:  # pragma: no cover - other systems
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            handle.close()

    def __enter__(self) -> WriteLock:
        self.acquire()
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()


def revision(root: Path) -> str:
    """16 hex digits that change whenever a data file of the workspace changes (names and bytes, in a fixed order)."""
    root = Path(root)
    files = [
        root / "profil.yaml",
        *sorted((root / "bibliotheques").glob("*.yaml")),
        *sorted((root / "cvs").glob("*.yaml")),
        root / "styles" / "theme.css",
    ]
    digest = hashlib.sha256()
    for path in files:
        try:
            data = path.read_bytes()
        except OSError:
            continue
        digest.update(path.relative_to(root).as_posix().encode("utf-8") + b"\0")
        digest.update(hashlib.sha256(data).digest())
    return digest.hexdigest()[:16]


# ------------------------------------------------------------------------------------------------ journal


def journal(root: Path, record: dict[str, Any]) -> None:
    """Add one line to the API journal. Never raises: a journal that cannot be written must not undo a save."""
    path = Path(root) / JOURNAL_NAME
    line = json.dumps({"date": datetime.now().isoformat(timespec="seconds"), **record}, ensure_ascii=False)
    try:
        if path.is_file() and path.stat().st_size > JOURNAL_MAX_BYTES:
            kept = path.read_text(encoding="utf-8", errors="replace").splitlines()[-JOURNAL_KEEP_LINES:]
            path.write_text("\n".join(kept) + "\n", encoding="utf-8")
        with path.open("a", encoding="utf-8") as stream:
            stream.write(line + "\n")
    except OSError:
        pass


def journal_tail(root: Path, count: int = 20) -> list[dict[str, Any]]:
    """The last `count` lines of the journal, oldest first; a damaged line is skipped."""
    path = Path(root) / JOURNAL_NAME
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[-max(count, 0) :]
    except OSError:
        return []
    found = []
    for line in lines:
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            found.append(value)
    return found


# ------------------------------------------------------------------------------------------------ the window


def process_alive(pid: int) -> bool:
    """True when a process with this id is running (best effort: False when it cannot be told)."""
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        kernel = ctypes.windll.kernel32  # type: ignore[attr-defined,unused-ignore]
        handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259  # STILL_ACTIVE
        finally:
            kernel.CloseHandle(handle)
    try:  # pragma: no cover - other systems
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def window_open(root: Path) -> bool:
    """True when the window holds the session lock of this workspace and its process is alive."""
    try:
        first = (Path(root) / SESSION_LOCK).read_text(encoding="utf-8", errors="replace").splitlines()[0]
        return process_alive(int(first.strip()))
    except (OSError, IndexError, ValueError):
        return False
