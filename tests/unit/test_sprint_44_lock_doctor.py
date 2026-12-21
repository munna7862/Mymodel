"""Sprint 44: owner-stamped locks and a doctor that only clears stale ones."""

import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from nova.cli.main import main as cli
from nova.locking import clear_if_stale, create_lock, inspect_lock
from nova.scheduler.learning_gate import ConsentStore, CycleLedger, LearningBusyError
from nova.training.model_registry import ModelRegistry, RegistryLockedError


def dead_pid() -> int:
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    return proc.pid


def write_owner(path: Path, **over):
    record = {"pid": dead_pid(), "host": socket.gethostname(), "process_started": 1.0,
              "purpose": "test", "created_utc": "2026-12-20T00:00:00+00:00"}
    record.update(over)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record))


def test_own_lock_is_live_and_never_cleared(tmp_path):
    lock = tmp_path / "x.lock"
    create_lock(lock, "test")
    assert inspect_lock(lock).state == "live"
    assert clear_if_stale(lock).state == "live" and lock.exists()


def test_dead_owner_is_stale_and_cleared(tmp_path):
    lock = tmp_path / "x.lock"
    write_owner(lock)
    assert inspect_lock(lock).state == "stale"
    assert clear_if_stale(lock).state == "cleared" and not lock.exists()


@pytest.mark.skipif(sys.platform == "win32", reason="zombie processes are POSIX-only")
def test_exited_but_unreaped_owner_is_stale(tmp_path):
    import time

    import psutil

    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    try:
        deadline = time.monotonic() + 30
        while psutil.Process(proc.pid).status() != psutil.STATUS_ZOMBIE:
            assert time.monotonic() < deadline
            time.sleep(0.05)
        lock = tmp_path / "x.lock"
        write_owner(lock, pid=proc.pid, process_started=psutil.Process(proc.pid).create_time())
        assert inspect_lock(lock).state == "stale"
    finally:
        proc.wait()


def test_reused_pid_counts_as_stale(tmp_path):
    lock = tmp_path / "x.lock"
    write_owner(lock, pid=os.getpid(), process_started=1.0)  # our pid, but a different start time
    assert inspect_lock(lock).state == "stale"


@pytest.mark.parametrize("content", [b"", b"1234", b"{not json", json.dumps({"pid": "x"}).encode()])
def test_unknown_owner_is_reported_not_removed(tmp_path, content):
    lock = tmp_path / "x.lock"
    lock.write_bytes(content)
    assert clear_if_stale(lock).state == "unknown_owner" and lock.exists()


def test_other_host_is_never_cleared(tmp_path):
    lock = tmp_path / "x.lock"
    write_owner(lock, host="some-other-machine")
    assert clear_if_stale(lock).state == "other_host" and lock.exists()


def test_free_lock(tmp_path):
    assert inspect_lock(tmp_path / "none.lock").state == "free"


def test_registry_and_learning_locks_carry_owner_records(tmp_path, monkeypatch):
    reg = ModelRegistry(registry_dir=tmp_path / "r", champion_dir=tmp_path / "c")
    seen = {}
    original = reg._load_manifest

    def peek():
        seen["registry"] = inspect_lock(reg.lock_file)
        return original()

    monkeypatch.setattr(reg, "_load_manifest", peek)
    reg.register_initial_champion(model_id="base", base_model_name_or_path="base", overall_score=0.5)
    assert seen["registry"].state == "live" and seen["registry"].owner["purpose"] == "model registry mutation"
    ledger = CycleLedger(tmp_path / "l" / "ledger.jsonl")
    ledger.begin_cycle()
    assert inspect_lock(ledger.running_path).owner["purpose"] == "learning cycle running"
    ledger.end_cycle()


def test_doctor_clears_a_crashed_registry_lock_then_work_resumes(tmp_path, capsys):
    reg = ModelRegistry(registry_dir=tmp_path / "r", champion_dir=tmp_path / "c")
    reg.register_initial_champion(model_id="base", base_model_name_or_path="base", overall_score=0.5)
    write_owner(reg.lock_file)
    with pytest.raises(RegistryLockedError, match="doctor"):
        reg.rollback()
    args = ["doctor", "locks", "--registry-dir", str(tmp_path / "r"),
            "--consent-path", str(tmp_path / "consent.json"), "--ledger-path", str(tmp_path / "l.jsonl")]
    assert cli(args) == 1  # read-only report flags the stale lock
    assert reg.lock_file.exists()
    assert cli(args + ["--fix"]) == 0
    assert not reg.lock_file.exists()
    assert "CLEARED" in capsys.readouterr().out


def test_doctor_leaves_unknown_and_live_locks(tmp_path):
    consent = tmp_path / "consent.json"
    ConsentStore(consent)  # no file needed
    lock = consent.with_name("consent.json.lock")
    lock.write_text("")
    args = ["doctor", "locks", "--registry-dir", str(tmp_path / "r"), "--consent-path", str(consent),
            "--ledger-path", str(tmp_path / "l.jsonl"), "--fix"]
    assert cli(args) == 1 and lock.exists()


def test_doctor_repair_pointer(tmp_path, capsys):
    reg = ModelRegistry(registry_dir=tmp_path / "r", champion_dir=tmp_path / "c")
    reg.register_initial_champion(model_id="base", base_model_name_or_path="base", overall_score=0.5)
    (tmp_path / "c" / "active_champion.json").unlink()
    assert cli(["doctor", "repair-pointer", "--registry-dir", str(tmp_path / "r"),
                "--champion-dir", str(tmp_path / "c")]) == 0
    assert "v1" in capsys.readouterr().out
    ModelRegistry(registry_dir=tmp_path / "r", champion_dir=tmp_path / "c")


def test_busy_consent_lock_message_points_to_doctor(tmp_path):
    ledger = CycleLedger(tmp_path / "ledger.jsonl")
    write_owner(ledger.running_path)
    with pytest.raises(LearningBusyError, match="doctor"):
        ledger.begin_cycle()


# ---------------------------------------------------------------- review fixes (Kira, #54)

@pytest.mark.parametrize("change", [
    {"process_started": None}, {"process_started": float("nan")}, {"process_started": 0},
    {"process_started": True}, {"pid": 0}, {"pid": -5}, {"pid": True}, {"host": ""}, {"created_utc": None},
])
def test_incomplete_owner_stamp_is_unknown_and_kept(tmp_path, change):
    lock = tmp_path / "x.lock"
    write_owner(lock)
    record = json.loads(lock.read_text())
    record.update(change)
    lock.write_text(json.dumps(record))
    assert clear_if_stale(lock).state == "unknown_owner" and lock.exists()


def test_owner_that_cannot_be_inspected_is_kept(tmp_path, monkeypatch):
    import psutil

    from nova import locking

    lock = tmp_path / "x.lock"
    write_owner(lock)

    class Denied:
        def __init__(self, pid):
            raise psutil.AccessDenied(pid)

    monkeypatch.setattr(locking.psutil, "Process", Denied)
    status = clear_if_stale(lock)
    assert status.state == "unverifiable" and lock.exists()


def test_running_doctor_guard_blocks_a_second_clear(tmp_path):
    from nova.locking import guard_path

    lock = tmp_path / "x.lock"
    write_owner(lock)
    create_lock(guard_path(lock), "other doctor")
    status = clear_if_stale(lock)
    assert status.state == "doctor_busy" and lock.exists()
    guard_path(lock).unlink()
    assert clear_if_stale(lock).state == "cleared" and not guard_path(lock).exists()


def test_replacement_owner_after_a_clear_is_never_removed(tmp_path):
    lock = tmp_path / "x.lock"
    write_owner(lock)
    assert clear_if_stale(lock).state == "cleared"
    create_lock(lock, "replacement worker")
    assert clear_if_stale(lock).state == "live" and lock.exists()


def test_concurrent_doctors_never_remove_a_new_owner(tmp_path):
    import threading

    lock = tmp_path / "x.lock"
    for _ in range(20):
        write_owner(lock)
        taken = threading.Event()
        errors = []

        def worker():
            while True:
                try:
                    create_lock(lock, "worker")
                    taken.set()
                    return
                except (FileExistsError, PermissionError):
                    pass

        def doctor():
            try:
                for _ in range(30):
                    clear_if_stale(lock)
            except Exception as e:  # noqa: BLE001
                errors.append(e)

        threads = [threading.Thread(target=worker)] + [threading.Thread(target=doctor) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        assert not errors and taken.is_set()
        status = inspect_lock(lock)
        assert status.state == "live" and status.owner["purpose"] == "worker"
        lock.unlink()


def test_windows_sharing_violation_on_clear_is_retried_then_kept(tmp_path, monkeypatch):
    from nova import locking

    lock = tmp_path / "x.lock"
    write_owner(lock)
    real_unlink = Path.unlink
    calls = {"n": 0}

    def flaky(self, missing_ok=False):
        if self == lock and calls["n"] < 3:
            calls["n"] += 1
            raise PermissionError(13, "used by another process")
        return real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", flaky)
    monkeypatch.setattr(locking, "_UNLINK_PAUSE", 0)
    assert clear_if_stale(lock).state == "cleared" and not lock.exists()

    write_owner(lock)
    calls["n"] = -10**6  # always fails
    status = clear_if_stale(lock)
    assert status.state == "in_use" and lock.exists() and not locking.guard_path(lock).exists()


def test_owner_changes_during_inspection(tmp_path, monkeypatch):
    from nova import locking

    path = tmp_path / "job.lock"
    write_owner(path)
    observe = locking._observe

    def release_and_replace(pid):
        if pid != os.getpid():
            path.unlink()
            create_lock(path, "replacement")
            return "absent", None
        return observe(pid)

    monkeypatch.setattr(locking, "_observe", release_and_replace)
    assert clear_if_stale(path).state != "cleared"
    assert inspect_lock(path).owner["purpose"] == "replacement"


@pytest.mark.parametrize("empty", [True, False])
def test_repair_wrong_registry_preserves_pointer(tmp_path, empty):
    champion = tmp_path / "champion"
    wrong = tmp_path / "typo"
    if empty:
        ModelRegistry(wrong, champion)
    reg = ModelRegistry(tmp_path / "real", champion)
    reg.register_initial_champion("champ", "base", 0.8)
    before = reg.pointer_file.read_bytes()
    assert cli(["doctor", "repair-pointer", "--registry-dir", str(wrong),
                "--champion-dir", str(champion)]) == 1
    assert reg.pointer_file.read_bytes() == before
    assert wrong.exists() == empty
