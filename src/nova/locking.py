"""Sprint 44: owner-stamped lock files and a safe stale-lock doctor.

Every NOVA lock file is created with O_EXCL and holds a small JSON owner record (pid, host, process start
time, purpose, created time). A lock is *stale* only when it was taken on this host and its owner process
is confirmed gone (or the pid now belongs to a newer process). Only stale locks are ever cleared, under a
per-lock doctor guard. Locks with no complete owner record (older versions or a crash mid-write), from
another host, or whose owner can't be inspected are reported, never removed automatically.
"""

from __future__ import annotations

import datetime
import json
import os
import socket
import time
from dataclasses import dataclass
from pathlib import Path
import math
from typing import Optional, Tuple, Union

import psutil


def _observe(pid: int) -> Tuple[str, Optional[float]]:
    """("alive", start time), ("absent", None) when the process is gone (an exited zombie counts as gone),
    or ("unknown", None) when it can't be inspected, for example access denied."""
    try:
        process = psutil.Process(pid)
        if process.status() == psutil.STATUS_ZOMBIE:
            return "absent", None
        return "alive", process.create_time()
    except psutil.NoSuchProcess:  # includes psutil.ZombieProcess
        return "absent", None
    except Exception:
        return "unknown", None


def owner_record(purpose: str) -> bytes:
    pid = os.getpid()
    state, started = _observe(pid)
    return json.dumps({
        "pid": pid, "host": socket.gethostname(), "process_started": started if state == "alive" else None,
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
    state: str  # free, live, stale, unknown_owner, other_host, unverifiable; doctor: cleared, doctor_busy, in_use
    detail: str

    def as_dict(self) -> dict:
        return {"path": str(self.path), "held": self.held, "state": self.state, "detail": self.detail,
                "owner": self.owner}


def _is_number(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def _read_owner(path: Path) -> Optional[dict]:
    """The owner record, or None unless it is complete: positive pid, host, purpose, finite start time."""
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
    if (type(data) is not dict or type(data.get("pid")) is not int or data["pid"] <= 0
            or not isinstance(data.get("host"), str) or not data["host"]
            or not isinstance(data.get("purpose"), str) or not _is_number(data.get("process_started"))
            or not isinstance(data.get("created_utc"), str)):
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
                          "held, but the file has no complete owner record; check no NOVA process is running, "
                          "then remove it by hand")
    if owner["host"] != socket.gethostname():
        return LockStatus(path, True, owner, "other_host", f"held by a process on host {owner['host']}")
    state, started = _observe(owner["pid"])
    if state == "unknown":
        return LockStatus(path, True, owner, "unverifiable",
                          f"owner process {owner['pid']} can't be inspected; left in place")
    if state == "absent":
        return LockStatus(path, True, owner, "stale", f"owner process {owner['pid']} is no longer running")
    if abs(started - owner["process_started"]) > 1.0:
        return LockStatus(path, True, owner, "stale",
                          f"pid {owner['pid']} now belongs to a different, newer process")
    return LockStatus(path, True, owner, "live", f"held by running process {owner['pid']} ({owner['purpose']})")


_UNLINK_ATTEMPTS = 50
_UNLINK_PAUSE = 0.02


def guard_path(path: Union[str, Path]) -> Path:
    path = Path(path)
    return path.with_name(path.name + ".doctor")


def clear_if_stale(path: Union[str, Path]) -> LockStatus:
    """Remove the lock only if it is stale, serialized with any other doctor clearing the same lock.

    A stale lock's owner is gone, so the only process that can remove it is a doctor, and doctors take
    an exclusive guard file first. While the stale file exists no worker can take the lock, so the file
    inspected under the guard is the file removed. An interrupted doctor leaves its guard behind; that
    fails closed (reported as doctor_busy) until someone removes the guard by hand.
    """
    path = Path(path)
    guard = guard_path(path)
    try:
        create_lock(guard, f"nova doctor clearing {path.name}")
    except (FileExistsError, PermissionError):
        # Don't open the lock here: on Windows an open handle makes the guard holder's unlink fail.
        return LockStatus(path, path.exists(), None, "doctor_busy",
                          f"another nova doctor is clearing this lock, or an interrupted one left {guard}; "
                          "check no doctor is running, then remove that file by hand")
    try:
        status = inspect_lock(path)
        if status.state != "stale":
            return status
        # The original owner could have released the lock and exited between
        # reading its record and observing its PID. Once confirmed gone it can
        # no longer release it, and the guard excludes competing doctors.
        try:
            if _read_owner(path) != status.owner:
                return inspect_lock(path)
        except FileNotFoundError:
            return LockStatus(path, False, None, "free", "released meanwhile")
        for attempt in range(_UNLINK_ATTEMPTS):
            try:
                path.unlink()
                return LockStatus(path, False, status.owner, "cleared", status.detail)
            except FileNotFoundError:
                return LockStatus(path, False, None, "free", "released meanwhile")
            except PermissionError:  # Windows: another process has the file open for reading
                time.sleep(_UNLINK_PAUSE)
        return LockStatus(path, True, status.owner, "in_use",
                          "stale, but the file is open in another process; run the doctor again")
    finally:
        guard.unlink(missing_ok=True)
