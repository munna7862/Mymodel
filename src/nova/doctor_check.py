"""Sprint 50: one read-only health report across locks, registry, run records, ledger, and consent.

Nothing here creates, repairs, or removes anything. Each finding is ``ok``, ``info``, or ``problem``;
``nova doctor check`` exits non-zero when any finding is a problem. Messages name the check and the
path (or ledger line numbers), never the contents of a record, consent, or ledger file.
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
    level: str  # "ok", "info", or "problem"
    detail: str

    def as_dict(self) -> dict:
        return {"area": self.area, "level": self.level, "detail": self.detail}


def _nonempty_str(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _aware_iso_timestamp(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = datetime.datetime.fromisoformat(value)
    except ValueError:
        return False
    return parsed.tzinfo is not None


def _valid_ledger_entry(entry: object) -> bool:
    if type(entry) is not dict:
        return False
    kind = entry.get("type")
    if kind not in LEDGER_TYPES or not _aware_iso_timestamp(entry.get("at_utc")):
        return False
    if kind == "claim":
        return (
            _nonempty_str(entry.get("consent_id"))
            and _nonempty_str(entry.get("attempt_id"))
            and type(entry.get("consent_version")) is int
            and entry["consent_version"] >= 1
        )
    if kind == "training_start":
        return (
            _nonempty_str(entry.get("consent_id"))
            and _nonempty_str(entry.get("attempt_id"))
            and _nonempty_str(entry.get("candidate_id"))
            and type(entry.get("lineage_hashes")) is list
            and type(entry.get("row_digests")) is list
        )
    return True


def _registry(registry_dir: Path, champion_dir: Path) -> List[Finding]:
    from nova.training.model_registry import ActiveChampionPointer, ModelRegistryManifest

    manifest_file = registry_dir / "registry_manifest.json"
    pointer_file = champion_dir / "active_champion.json"

    if manifest_file.is_symlink():
        return [Finding("registry", "problem", f"registry manifest {manifest_file} is a symlink")]
    if pointer_file.is_symlink():
        return [Finding("registry", "problem", f"champion pointer {pointer_file} is a symlink")]

    if not manifest_file.exists():
        if pointer_file.exists():
            return [Finding(
                "registry", "problem",
                f"orphan champion pointer at {pointer_file} with missing registry manifest {manifest_file}",
            )]
        return [Finding("registry", "info", f"no registry at {registry_dir} yet")]

    if not manifest_file.is_file():
        return [Finding("registry", "problem", f"registry manifest {manifest_file} is not a regular file")]

    try:
        manifest = ModelRegistryManifest.model_validate(json.loads(manifest_file.read_text(encoding="utf-8")))
    except Exception:
        return [Finding("registry", "problem", f"registry manifest {manifest_file} is unreadable or malformed")]

    if manifest.pending_activation is not None:
        return [Finding(
            "registry", "problem",
            f"interrupted activation recorded in {manifest_file}; run `nova doctor repair-pointer`",
        )]

    pointer: Optional[ActiveChampionPointer] = None
    if pointer_file.exists():
        if not pointer_file.is_file():
            return [Finding("registry", "problem", f"champion pointer {pointer_file} is not a regular file")]
        try:
            pointer = ActiveChampionPointer.model_validate(json.loads(pointer_file.read_text(encoding="utf-8")))
        except Exception:
            return [Finding("registry", "problem", f"champion pointer {pointer_file} is unreadable or malformed")]

    active = manifest.active_champion_version
    if active is None:
        if pointer is not None:
            return [Finding(
                "registry", "problem",
                f"orphan champion pointer at {pointer_file}; registry manifest {manifest_file} has no active champion",
            )]
        return [Finding("registry", "info", f"registry at {registry_dir} has no active champion yet")]

    if not champion_dir.is_dir():
        return [Finding(
            "registry", "problem",
            f"registry exists but the champion folder {champion_dir} is missing; run `nova doctor repair-pointer`",
        )]
    if active not in manifest.versions:
        return [Finding(
            "registry", "problem",
            f"registry manifest {manifest_file} names active champion '{active}' which is not registered",
        )]

    version = manifest.versions[active]
    if (
        pointer is None
        or pointer.active_version != active
        or pointer.model_id != version.model_id
        or pointer.adapter_path != version.adapter_path
    ):
        return [Finding(
            "registry", "problem",
            f"champion pointer {pointer_file} does not match manifest version '{active}'; "
            "run `nova doctor repair-pointer`",
        )]
    return [Finding("registry", "ok", f"active champion {active} ({version.model_id}); pointer matches")]


def _records(records_dir: Path, dataset_dir: Optional[Path]) -> List[Finding]:
    from nova.evaluation.run_record import (
        RunRecordError,
        base_profile,
        load_record,
        record_digest,
        verify_record,
    )

    if records_dir.is_symlink():
        return [Finding("records", "problem", f"evaluations directory {records_dir} is a symlink")]
    if not records_dir.exists():
        return [Finding("records", "info", "no imported run records")]
    if not records_dir.is_dir():
        return [Finding("records", "problem", f"evaluations path {records_dir} is not a directory")]

    findings: List[Finding] = []
    count = 0
    for path in sorted(records_dir.iterdir()):
        if path.name.endswith(".staging"):
            findings.append(Finding(
                "records", "problem",
                f"leftover staging file {path.name}; an import was interrupted, and the file can be removed by hand",
            ))
            continue
        if path.suffix != ".json" or path.is_symlink() or not path.is_file():
            findings.append(Finding("records", "problem", f"unexpected entry {path.name} in {records_dir}"))
            continue
        count += 1
        try:
            record = load_record(path)
            if (
                type(record) is not dict
                or record.get("record_sha256") != record_digest(record)
                or record.get("run_id") != path.stem
            ):
                raise RunRecordError("Stored run record failed its integrity check.")
            profile = base_profile(record.get("base"))
            if dataset_dir is not None:
                verify_record(record, dataset_dir)
        except (RunRecordError, ValueError) as exc:
            findings.append(Finding("records", "problem", f"{path.name}: {exc}"))
            continue
        suffix = "; scores re-verified" if dataset_dir is not None else ""
        findings.append(Finding("records", "ok", f"{path.name}: intact, base {profile}{suffix}"))
    if not count and not findings:
        findings.append(Finding("records", "info", "no imported run records"))
    return findings


def _locks(paths: List[Path]) -> List[Finding]:
    findings: List[Finding] = []
    for path in paths:
        status = inspect_lock(path)
        if status.state != "free":
            level = "info" if status.state == "live" else "problem"
            findings.append(Finding("locks", level, f"[{status.state}] {path}: {status.detail}"))
        guard = guard_path(path)
        if guard.exists() or guard.is_symlink():
            findings.append(Finding(
                "locks", "problem",
                f"doctor guard {guard} is present; a `--fix` run is in progress or was interrupted",
            ))
    if not findings:
        findings.append(Finding("locks", "ok", "no NOVA locks held"))
    return findings


def _ledger(ledger_path: Path) -> List[Finding]:
    if ledger_path.is_symlink():
        return [Finding("ledger", "problem", f"learning ledger {ledger_path} is a symlink")]
    if not ledger_path.exists():
        return [Finding("ledger", "info", "no learning ledger yet")]
    if not ledger_path.is_file():
        return [Finding("ledger", "problem", f"learning ledger {ledger_path} is not a regular file")]
    try:
        lines = ledger_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return [Finding("ledger", "problem", f"{ledger_path} can't be read")]

    bad: List[int] = []
    entries = 0
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            bad.append(number)
            continue
        if not _valid_ledger_entry(entry):
            bad.append(number)
            continue
        entries += 1
    if bad:
        shown = ", ".join(str(n) for n in bad[:5]) + (" ..." if len(bad) > 5 else "")
        return [Finding("ledger", "problem", f"{len(bad)} unreadable or invalid ledger line(s): {shown}")]
    return [Finding("ledger", "ok", f"{entries} ledger entries valid")]


def _consent(consent_path: Path, now: Optional[datetime.datetime]) -> List[Finding]:
    from nova.scheduler.learning_gate import ConsentStore, _utc_now

    if consent_path.is_symlink():
        return [Finding("consent", "problem", f"consent file {consent_path} is a symlink")]
    if not consent_path.exists():
        return [Finding("consent", "info", "learning is off: no consent has been given")]
    consent, _ = ConsentStore(consent_path).read()
    if consent is None:
        return [Finding("consent", "problem", "consent file is unreadable or malformed; learning stays off")]
    reason = consent.problem(now or _utc_now())
    if reason is not None:
        return [Finding("consent", "info", f"learning is off: {reason}")]
    return [Finding(
        "consent", "info",
        f"learning is on until {consent.expires_at_utc.isoformat()} (consent v{consent.version} by {consent.granted_by})",
    )]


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
    locks = [
        registry_dir / ".registry.lock",
        consent_path.with_name(consent_path.name + ".lock"),
        ledger_path.with_name(ledger_path.name + ".lock"),
        ledger_path.with_name(ledger_path.name + ".running"),
    ]
    return (
        _locks(locks)  # first, before anything else could take a lock
        + _registry(registry_dir, champion_dir)
        + _records(registry_dir / "evaluations", Path(dataset_dir) if dataset_dir else None)
        + _ledger(ledger_path)
        + _consent(consent_path, now)
    )
