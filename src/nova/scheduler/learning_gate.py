"""Sprint 43: opt-in gate for the autonomous learning loop.

The idle training loop runs only while an explicit, unexpired, unrevoked consent exists. Every cycle is
bound to that consent's id and version, claims a slot in a persistent ledger before training (so a
restart or a second scheduler cannot exceed the daily cap), filters samples to the consented sources,
drops samples that mention frozen held-out benchmark entities, and re-reads the consent before
training, at every training step and before registering a candidate.

Nothing here changes the champion, publishes anything or widens what data the loop may read.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import tempfile
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple, Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from nova.locking import create_lock
from nova.training.candidate_collector import CandidateSample, EligibleSource

MAX_GRANT = datetime.timedelta(days=7)
CAP_WINDOW = datetime.timedelta(hours=24)


def _utc_now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


class LearningGateError(Exception):
    """Base class for learning gate refusals."""


class LearningBusyError(LearningGateError):
    """Another learning cycle (or ledger writer) holds the lock."""


class CycleCapReached(LearningGateError):
    """The consent's cycles-per-day cap is used up."""


class LearningConsent(BaseModel):
    """An operator's explicit, time-limited permission for the learning loop."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    consent_id: str = Field(..., pattern=r"^[0-9a-f]{32}$")
    version: int = Field(..., ge=1)
    granted_by: str = Field(..., min_length=1, max_length=120)
    granted_at_utc: datetime.datetime
    expires_at_utc: datetime.datetime
    allowed_sources: List[EligibleSource] = Field(..., min_length=1)
    allow_synthetic: bool = False
    max_cycles_per_day: int = Field(..., ge=1, le=24)
    revoked: bool = False
    revoked_at_utc: Optional[datetime.datetime] = None

    @field_validator("granted_by")
    @classmethod
    def _named(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("granted_by must name a person")
        return v.strip()

    @field_validator("granted_at_utc", "expires_at_utc", "revoked_at_utc")
    @classmethod
    def _aware(cls, v: Optional[datetime.datetime]) -> Optional[datetime.datetime]:
        if v is not None and v.tzinfo is None:
            raise ValueError("timestamps must include a time zone")
        return v

    @field_validator("allowed_sources")
    @classmethod
    def _unique(cls, v: List[EligibleSource]) -> List[EligibleSource]:
        if len(set(v)) != len(v):
            raise ValueError("allowed_sources must not repeat")
        return v

    def problem(self, now: datetime.datetime) -> Optional[str]:
        """Why this consent does not allow learning at ``now``, or None when it does."""
        if self.revoked:
            return "consent was revoked"
        if self.expires_at_utc - self.granted_at_utc > MAX_GRANT:
            return "consent is longer than the 7-day maximum"
        if not self.expires_at_utc > self.granted_at_utc:
            return "consent has no valid duration"
        if now < self.granted_at_utc:
            return "consent is not yet active"
        if now >= self.expires_at_utc:
            return "consent has expired"
        return None

    def same_grant(self, other: Optional["LearningConsent"]) -> bool:
        return other is not None and (other.consent_id, other.version) == (self.consent_id, self.version)


class ConsentStore:
    """Reads and writes the consent file atomically. A missing or malformed file means no consent.

    Grants and revocations hold a short lock that the scheduler also takes for its final consent check
    and candidate registration, so a completed revocation can never land between the two.
    """

    def __init__(self, path: Union[str, Path], lock_timeout_s: float = 30.0) -> None:
        self.path = Path(path)
        self.lock_path = self.path.with_name(self.path.name + ".lock")
        self.history_path = self.path.with_name(self.path.name + ".history.jsonl")
        self.lock_timeout_s = lock_timeout_s

    @contextmanager
    def locked(self) -> Iterator[None]:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + self.lock_timeout_s
        while True:
            try:
                create_lock(self.lock_path, "learning consent change or final check")
                break
            except (FileExistsError, PermissionError):  # Windows: a lock being deleted raises EACCES
                if time.monotonic() >= deadline:
                    raise LearningBusyError(f"Consent is locked ('{self.lock_path}').")
                time.sleep(0.02)
        try:
            yield
        finally:
            self.lock_path.unlink(missing_ok=True)

    def read(self) -> Tuple[Optional[LearningConsent], Optional[str]]:
        if not self.path.exists():
            return None, "learning is off: no consent has been given"
        try:
            return LearningConsent.model_validate(json.loads(self.path.read_text(encoding="utf-8"))), None
        except (OSError, ValueError, ValidationError):
            return None, "learning is off: the consent file is unreadable or malformed"

    def check(self, now: Optional[datetime.datetime] = None) -> Tuple[Optional[LearningConsent], Optional[str]]:
        consent, problem = self.read()
        if consent is None:
            return None, problem
        reason = consent.problem(now or _utc_now())
        if reason:
            return None, f"learning is off: {reason}"
        return consent, None

    def _write(self, consent: LearningConsent) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, staging = tempfile.mkstemp(prefix=f".{self.path.name}.", suffix=".staging", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(json.dumps(consent.model_dump(mode="json"), indent=2, sort_keys=True) + "\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(staging, self.path)
        finally:
            Path(staging).unlink(missing_ok=True)

    def grant(
        self,
        granted_by: str,
        days: float,
        allowed_sources: List[EligibleSource],
        *,
        allow_synthetic: bool = False,
        max_cycles_per_day: int = 1,
        now: Optional[datetime.datetime] = None,
    ) -> LearningConsent:
        if not 0 < days <= MAX_GRANT.days:
            raise ValueError(f"days must be more than 0 and at most {MAX_GRANT.days}")
        with self.locked():
            return self._grant(granted_by, days, allowed_sources, allow_synthetic, max_cycles_per_day, now)

    def _check_history_target(self) -> None:
        if self.history_path.parent.is_symlink():
            raise LearningGateError(f"Consent history directory is a symlink ('{self.history_path.parent}').")
        if self.history_path.is_symlink():
            raise LearningGateError(f"Consent history file is a symlink ('{self.history_path}').")
        if self.history_path.exists() and not self.history_path.is_file():
            raise LearningGateError(f"Consent history path is not a regular file ('{self.history_path}').")

    def _append_history(self, event: Dict[str, Any]) -> None:
        self._check_history_target()
        self.history_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.history_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(event, sort_keys=True) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def _grant(self, granted_by, days, allowed_sources, allow_synthetic, max_cycles_per_day, now):
        now = now or _utc_now()
        previous, _ = self.read()
        self._check_history_target()
        consent = LearningConsent(
            consent_id=uuid.uuid4().hex,
            version=(previous.version + 1) if previous else 1,
            granted_by=granted_by,
            granted_at_utc=now,
            expires_at_utc=now + datetime.timedelta(days=days),
            allowed_sources=list(allowed_sources),
            allow_synthetic=allow_synthetic,
            max_cycles_per_day=max_cycles_per_day,
        )
        self._write(consent)
        self._append_history({
            "event": "granted",
            "at_utc": now.isoformat(),
            "consent_id": consent.consent_id,
            "version": consent.version,
            "expires_at_utc": consent.expires_at_utc.isoformat(),
            "allowed_sources": [s.value for s in consent.allowed_sources],
            "allow_synthetic": consent.allow_synthetic,
            "max_cycles_per_day": consent.max_cycles_per_day,
        })
        return consent

    def revoke(self, now: Optional[datetime.datetime] = None) -> Optional[LearningConsent]:
        with self.locked():
            return self._revoke(now)

    def _revoke(self, now: Optional[datetime.datetime]) -> Optional[LearningConsent]:
        previous, _ = self.read()
        if previous is None:
            if self.path.exists():
                self.path.unlink()  # a malformed file grants nothing; removing it changes nothing either
            return None
        self._check_history_target()
        revoked_at = now or _utc_now()
        revoked = previous.model_copy(update={
            "version": previous.version + 1, "revoked": True, "revoked_at_utc": revoked_at,
        })
        self._write(revoked)
        self._append_history({
            "event": "revoked",
            "at_utc": revoked_at.isoformat(),
            "consent_id": revoked.consent_id,
            "version": revoked.version,
        })
        return revoked


class CycleLedger:
    """Append-only JSON-lines audit of learning cycles, with a persistent per-consent daily cap."""

    def __init__(self, path: Union[str, Path], lock_timeout_s: float = 2.0) -> None:
        self.path = Path(path)
        self.lock_path = self.path.with_name(self.path.name + ".lock")
        self.running_path = self.path.with_name(self.path.name + ".running")
        self.lock_timeout_s = lock_timeout_s

    @staticmethod
    def _acquire(path: Path) -> None:
        create_lock(path, "learning ledger" if path.suffix == ".lock" else "learning cycle running")

    @contextmanager
    def _locked(self) -> Iterator[None]:
        deadline = time.monotonic() + self.lock_timeout_s
        while True:
            try:
                self._acquire(self.lock_path)
                break
            except (FileExistsError, PermissionError):  # Windows: a lock being deleted raises EACCES
                if time.monotonic() >= deadline:
                    raise LearningBusyError(f"Learning ledger is locked ('{self.lock_path}').")
                time.sleep(0.05)
        try:
            yield
        finally:
            self.lock_path.unlink(missing_ok=True)

    def begin_cycle(self) -> None:
        """Only one cycle at a time, across processes. A crash leaves the marker for manual removal."""
        try:
            self._acquire(self.running_path)
        except (FileExistsError, PermissionError):  # Windows: a lock being deleted raises EACCES
            raise LearningBusyError(
                f"Another learning cycle is running ('{self.running_path}'). If no NOVA process is "
                "running, run `nova doctor locks --fix` to clear it."
            )

    def end_cycle(self) -> None:
        self.running_path.unlink(missing_ok=True)

    def entries(self) -> List[Dict[str, Any]]:
        if not self.path.exists():
            return []
        out = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                out.append(json.loads(line))
        return out

    def _append(self, entry: Dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, sort_keys=True) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def claim(self, consent: LearningConsent, now: Optional[datetime.datetime] = None) -> str:
        """Count this attempt before any training starts; refuse when the 24-hour cap is used up."""
        now = now or _utc_now()
        with self._locked():
            used = 0
            for e in self.entries():
                if e.get("type") == "claim" and e.get("consent_id") == consent.consent_id:
                    at = datetime.datetime.fromisoformat(e["at_utc"])
                    if now - at < CAP_WINDOW:
                        used += 1
            if used >= consent.max_cycles_per_day:
                raise CycleCapReached(
                    f"{used} of {consent.max_cycles_per_day} learning cycles used in the last 24 hours"
                )
            attempt_id = uuid.uuid4().hex[:16]
            self._append({"type": "claim", "attempt_id": attempt_id, "consent_id": consent.consent_id,
                          "consent_version": consent.version, "at_utc": now.isoformat()})
            return attempt_id

    def record_training_start(self, consent: LearningConsent, attempt_id: str, candidate_id: str,
                              rows: List[Dict[str, Any]]) -> None:
        """Bind a candidate's checkpoints to the consent and the exact rows that produced them (digests only)."""
        with self._locked():
            self._append({"type": "training_start", "at_utc": _utc_now().isoformat(),
                          "attempt_id": attempt_id, "candidate_id": candidate_id,
                          "consent_id": consent.consent_id, "consent_version": consent.version,
                          "lineage_hashes": sorted(str(r.get("lineage_hash")) for r in rows),
                          "row_digests": sorted(row_digest(r) for r in rows)})

    def training_provenance(self, candidate_id: str) -> Optional[Dict[str, Any]]:
        starts = [e for e in self.entries() if e.get("type") == "training_start"
                  and e.get("candidate_id") == candidate_id]
        return starts[0] if starts else None

    def record_outcome(self, **fields: Any) -> None:
        with self._locked():
            self._append({"type": "outcome", "at_utc": _utc_now().isoformat(), **fields})


def row_digest(row: Dict[str, Any]) -> str:
    """Digest of exactly what a training row feeds the model, plus its source and lineage."""
    fields = {k: row.get(k) for k in ("prompt", "completion", "source_type", "lineage_hash")}
    return hashlib.sha256(json.dumps(fields, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


class HeldOutGuard:
    """Drops samples that mention an entity from the frozen held-out benchmark splits.

    This is an exact-name guard against copying benchmark content into training. It is not a semantic
    guarantee: a paraphrase that never names a held-out entity passes.
    """

    def __init__(self, dataset_dir: Union[str, Path]) -> None:
        from nova.evaluation.run_record import PINNED_SPLITS, load_split

        names = set()
        for split in PINNED_SPLITS:
            for row in load_split(dataset_dir, split):
                names.update(n.casefold() for n in (row["entity"], row["a"]["entity"], row["b"]["entity"]))
        self._names = names

    def problem(self, sample: CandidateSample) -> Optional[str]:
        return self.problem_text(f"{sample.input_text}\n{sample.target_text}")

    def problem_text(self, text: str) -> Optional[str]:
        text = text.casefold()
        for word in re.findall(r"[^\W\d_]+", text):
            if word in self._names:
                return "mentions a held-out benchmark entity"
        return None


class LearningGate:
    """Everything the scheduler needs to run a consented, capped and audited cycle."""

    def __init__(self, consent_store: ConsentStore, ledger: CycleLedger,
                 heldout_dataset_dir: Optional[Union[str, Path]]) -> None:
        self.consent_store = consent_store
        self.ledger = ledger
        self.heldout_dataset_dir = heldout_dataset_dir

    def guard(self) -> Tuple[Optional[HeldOutGuard], Optional[str]]:
        if self.heldout_dataset_dir is None:
            return None, "learning is off: no held-out benchmark is configured for the contamination guard"
        try:
            return HeldOutGuard(self.heldout_dataset_dir), None
        except Exception:
            return None, "learning is off: the held-out benchmark could not be verified"

    def still_valid(self, consent: LearningConsent) -> bool:
        current, _ = self.consent_store.check()
        return consent.same_grant(current)

    @staticmethod
    def scope_problem(consent: LearningConsent, sample: CandidateSample) -> Optional[str]:
        if sample.source_type not in consent.allowed_sources:
            return f"source {sample.source_type.value} is not in the consent"
        if sample.is_synthetic and not consent.allow_synthetic:
            return "synthetic samples are not in the consent"
        return None
