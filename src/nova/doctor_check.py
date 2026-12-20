"""Sprint 50: one read-only health report across the registry, run records, locks, ledger and consent.

Nothing here creates, repairs or removes anything. Each finding is ``ok``, ``info`` or ``problem``;
``nova doctor check`` exits non-zero when any finding is a problem. Messages name the check and the
path, never the contents of a record or consent file.
"""

from __future__ import annotations

import datetime
import json
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Union

from nova.locking import guard_path, inspect_lock

LEDGER_TYPES = {"claim", "training_start", "outcome"}


@dataclass(frozen=True)
class Finding:
    area: str
    level: str  # "ok", "info" or "problem"
    detail: str

    def as_dict(self) -> dict:
        return {"area": self.area, "level": self.level, "detail": self.detail}


def _registry(registry_dir: Path, champion_dir: Path) -> List[Finding]:
    from nova.training.model_registry import ModelRegistry, ModelRegistryError

    manifest = registry_dir / "registry_manifest.json"
    if not manifest.exists():
        return [Finding("registry", "info", f"no registry at {registry_dir} yet")]
    if not champion_dir.is_dir():
        return [Finding("registry", "problem", f"registry exists but the champion folder {champion_dir} is missing; "
                                               "run `nova doctor repair-pointer`")]
    try:
        registry = ModelRegistry(registry_dir=registry_dir, champion_dir=champion_dir)
        active = registry.get_active_champion()
    except ModelRegistryError as e:
        return [Finding("registry", "problem", f"{type(e).__name__}: {e}")]
    return [Finding("registry", "ok", f"active champion {active.version} ({active.model_id}); pointer matches")]


def _records(records_dir: Path, dataset_dir: Optional[Path]) -> List[Finding]:
    from nova.evaluation.run_record import (
        RunRecordError, base_profile, load_record, record_digest, verify_record,
    )

    if not records_dir.is_dir():
        return [Finding("records", "info", "no imported run records")]
    findings, count = [], 0
    for path in sorted(records_dir.iterdir()):
        if path.name.endswith(".staging"):
            findings.append(Finding("records", "problem", f"leftover staging file {path.name}; an import was "
                                                          "interrupted, and the file can be removed by hand"))
            continue
        if path.suffix != ".json" or path.is_symlink() or not path.is_file():
            findings.append(Finding("records", "problem", f"unexpected entry {path.name} in {records_dir}"))
            continue
        count += 1
        try:
            record = load_record(path)
            if (type(record) is not dict or record.get("record_sha256") != record_digest(record)
                    or record.get("run_id") != path.stem):
                raise RunRecordError("Stored run record failed its integrity check.")
            profile = base_profile(record.get("base"))
            if dataset_dir is not None:
                verify_record(record, dataset_dir)
        except (RunRecordError, ValueError) as e:
            findings.append(Finding("records", "problem", f"{path.name}: {e}"))
            continue
        findings.append(Finding("records", "ok", f"{path.name}: intact, base {profile}"
                                                 + ("; scores re-verified" if dataset_dir else "")))
    if not count and not findings:
        findings.append(Finding("records", "info", "no imported run records"))
    return findings


def _locks(paths: List[Path]) -> List[Finding]:
    findings = []
    for path in paths:
        status = inspect_lock(path)
        if status.state != "free":
            level = "info" if status.state == "live" else "problem"
            findings.append(Finding("locks", level, f"[{status.state}] {path}: {status.detail}"))
        guard = guard_path(path)
        if guard.exists():
            findings.append(Finding("locks", "problem", f"doctor guard {guard} is present; a `--fix` run is "
                                                        "in progress or was interrupted"))
    if not findings:
        findings.append(Finding("locks", "ok", "no NOVA locks held"))
    return findings


def _ledger(ledger_path: Path) -> List[Finding]:
    if not ledger_path.exists():
        return [Finding("ledger", "info", "no learning ledger yet")]
    try:
        lines = ledger_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return [Finding("ledger", "problem", f"{ledger_path} can't be read")]
    bad, entries = [], 0
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            bad.append(number)
            continue
        if type(entry) is not dict or entry.get("type") not in LEDGER_TYPES:
            bad.append(number)
            continue
        entries += 1
    if bad:
        shown = ", ".join(str(n) for n in bad[:5]) + (" ..." if len(bad) > 5 else "")
        return [Finding("ledger", "problem", f"{len(bad)} unreadable ledger line(s): {shown}")]
    return [Finding("ledger", "ok", f"{entries} ledger entries readable")]


def _consent(consent_path: Path, now: Optional[datetime.datetime]) -> List[Finding]:
    from nova.scheduler.learning_gate import ConsentStore

    store = ConsentStore(consent_path)
    consent, problem = store.read()
    if consent is None and consent_path.exists():
        return [Finding("consent", "problem", "consent file is unreadable or malformed; learning stays off")]
    if consent is None:
        return [Finding("consent", "info", "learning is off: no consent has been given")]
    valid, reason = store.check(now)
    if valid is None:
        return [Finding("consent", "info", reason or "learning is off")]
    return [Finding("consent", "info", f"learning is on until {valid.expires_at_utc.isoformat()} "
                                       f"(consent v{valid.version} by {valid.granted_by})")]


def run_checks(
    registry_dir: Union[str, Path] = "models/registry",
    champion_dir: Union[str, Path] = "models/champion",
    consent_path: Union[str, Path] = "config/learning_consent.json",
    ledger_path: Union[str, Path] = "models/learning/ledger.jsonl",
    dataset_dir: Optional[Union[str, Path]] = None,
    now: Optional[datetime.datetime] = None,
) -> List[Finding]:
    registry_dir, champion_dir = Path(registry_dir), Path(champion_dir)
    consent_path, ledger_path = Path(consent_path), Path(ledger_path)
    locks = [registry_dir / ".registry.lock", consent_path.with_name(consent_path.name + ".lock"),
             ledger_path.with_name(ledger_path.name + ".lock"), ledger_path.with_name(ledger_path.name + ".running")]
    return (
        _locks(locks)  # first, before anything else could take a lock
        + _registry(registry_dir, champion_dir)
        + _records(registry_dir / "evaluations", Path(dataset_dir) if dataset_dir else None)
        + _ledger(ledger_path)
        + _consent(consent_path, now)
    )
