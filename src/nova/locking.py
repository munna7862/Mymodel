"""Sprint 44: owner-stamped lock files and a safe stale-lock doctor.

Every NOVA lock file is created with O_EXCL and holds a small JSON owner record (pid, host, process start
time, purpose, created time). A lock is *stale* only when it was taken on this host and its owner process
is gone (or the pid now belongs to a newer process). Only stale locks are ever cleared, and clearing
re-reads the record first so a lock that changed hands is left alone. Locks with no readable owner record
(older versions or a crash mid-write) are reported, never removed automatically.
"""

from __future__ import annotations

import datetime
import json
import os
import socket
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Union

import psutil


def _process_started(pid: int) -> Optional[float]:
    """Start time of a running process, or None if it is gone (an exited zombie counts as gone)."""
    try:
        process = psutil.Process(pid)
        if process.status() == psutil.STATUS_ZOMBIE:
            return None
        return process.create_time()
    except (psutil.Error, ValueError, OSError):
        return None


def owner_record(purpose: str) -> bytes:
    pid = os.getpid()
    return json.dumps({
        "pid": pid, "host": socket.gethostname(), "process_started": _process_started(pid),
        "purpose": purpose, "created_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }, sort_keys=True).encode("utf-8")


def create_lock(path: Union[str, Path], purpose: str) -> None:
    """Create ``path`` exclusively with an owner record. Raises FileExistsError if it is held."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    try:
        os.write(fd, owner_record(purpose))
    finally:
        os.close(fd)


@dataclass(frozen=True)
class LockStatus:
    path: Path
    held: bool
    owner: Optional[dict]
    state: str  # "free", "live", "stale", "unknown_owner", "other_host"
    detail: str

    def as_dict(self) -> dict:
        return {"path": str(self.path), "held": self.held, "state": self.state, "detail": self.detail,
                "owner": self.owner}


def _read_owner(path: Path) -> Optional[dict]:
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        raise
    except OSError:
        return None
    try:
        data = json.loads(raw)
    except (UnicodeDecodeError, ValueError):
        return None
    if (type(data) is not dict or type(data.get("pid")) is not int or not isinstance(data.get("host"), str)
            or not isinstance(data.get("purpose"), str)):
        return None
    return data


def inspect_lock(path: Union[str, Path]) -> LockStatus:
    path = Path(path)
    try:
        owner = _read_owner(path)
    except FileNotFoundError:
        return LockStatus(path, False, None, "free", "not held")
    if owner is None:
        return LockStatus(path, True, None, "unknown_owner",
                          "held, but the file has no owner record; check no NOVA process is running, then "
                          "remove it by hand")
    if owner["host"] != socket.gethostname():
        return LockStatus(path, True, owner, "other_host", f"held by a process on host {owner['host']}")
    started = _process_started(owner["pid"])
    recorded = owner.get("process_started")
    if started is None:
        return LockStatus(path, True, owner, "stale", f"owner process {owner['pid']} is no longer running")
    if isinstance(recorded, (int, float)) and abs(started - recorded) > 1.0:
        return LockStatus(path, True, owner, "stale",
                          f"pid {owner['pid']} now belongs to a different, newer process")
    return LockStatus(path, True, owner, "live", f"held by running process {owner['pid']} ({owner['purpose']})")


def clear_if_stale(path: Union[str, Path]) -> LockStatus:
    """Remove the lock only if it is stale now and its owner record is unchanged since inspection."""
    status = inspect_lock(path)
    if status.state != "stale":
        return status
    try:
        if _read_owner(Path(path)) != status.owner:
            return inspect_lock(path)
        Path(path).unlink()
    except FileNotFoundError:
        return LockStatus(Path(path), False, None, "free", "released by its owner meanwhile")
    return LockStatus(Path(path), False, status.owner, "cleared", status.detail)
