"""Versioned Champion Model Registry, Pointer Governance & Rollback Engine.

Manages immutable champion versions, lineage manifests, canary health validation,
pointer-based champion activation, and automatic/manual rollback workflows.
"""

from __future__ import annotations

import asyncio
import datetime
import enum
import hashlib
import json
import os
import re
import shutil
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Set, Tuple, Union

from pydantic import BaseModel, Field, field_validator

from nova.evaluation.evaluator import CandidateComparisonReport, EvaluationReport
from nova.locking import create_lock
from nova.evaluation.run_record import (
    RunRecordError,
    base_profile,
    canonical as record_bytes,
    load_record,
    matches_report,
    record_digest,
    report_from_record,
    verify_record,
)
from nova.training.promotion import (
    PromotionDecision,
    PromotionEngine,
    PromotionPolicy,
    PromotionVerdict,
)


# ============================================================================
# Exceptions
# ============================================================================

class ModelRegistryError(Exception):
    """Base exception for model registry and promotion governance errors."""
    pass


class VersionNotFoundError(ModelRegistryError):
    """Raised when a specified champion version does not exist in the registry."""
    pass


class ChampionPointerError(ModelRegistryError):
    """Raised when the active champion pointer cannot be resolved or updated safely."""
    pass


class NoPreviousChampionError(ModelRegistryError):
    """Raised when a rollback is requested but no previous champion version exists in lineage."""
    pass


class RegistryCorruptionError(ModelRegistryError):
    """Raised when the registry manifest file is corrupted or fails integrity validation."""
    pass


class SecurityViolationError(ModelRegistryError):
    """Raised when a path traversal, unverified binary, or security violation is detected."""
    pass


class RegistryLockedError(ModelRegistryError):
    """Raised when another process holds the registry's exclusive mutation lock."""
    pass


class ArtifactIntegrityError(ModelRegistryError):
    """Raised when an adapter artifact is missing or does not match its recorded SHA-256."""
    pass


class PromotionControlError(ModelRegistryError):
    """Raised when a promotion request fails a registry-side control (binding, approval, evidence)."""
    pass


class CanaryProbeError(ModelRegistryError):
    """Raised when a canary / shadow runtime health probe fails."""
    pass


# ============================================================================
# Schemas & Enums
# ============================================================================

class ChampionStatus(str, enum.Enum):
    """Lifecycle status of a champion version in the registry."""
    ACTIVE = "ACTIVE"
    PREVIOUS = "PREVIOUS"
    CANARY = "CANARY"
    ROLLED_BACK = "ROLLED_BACK"
    ARCHIVED = "ARCHIVED"


class CanaryProbeResult(BaseModel):
    """Execution telemetry from a canary runtime health check."""
    probe_id: str = Field(default_factory=lambda: f"probe_{uuid.uuid4().hex[:8]}")
    version: str
    passed: bool
    latency_ms: float = 0.0
    vram_used_mb: float = 0.0
    sample_prompt: Optional[str] = None
    sample_response: Optional[str] = None
    error_message: Optional[str] = None
    timestamp_utc: str = Field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )


class RollbackEvent(BaseModel):
    """Immutable audit record of a model rollback operation."""
    event_id: str = Field(default_factory=lambda: f"rb_{uuid.uuid4().hex[:8]}")
    from_version: str
    to_version: str
    reason: str
    triggered_by: str = "automated_engine"
    timestamp_utc: str = Field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )
    success: bool = True
    metadata: Dict[str, Any] = Field(default_factory=dict)


class ChampionVersion(BaseModel):
    """Immutable metadata and lineage record for a registered champion version."""
    version: str = Field(..., description="Semantic or sequential version identifier (e.g. 'v1', 'v2').")
    model_id: str = Field(..., description="Unique model or candidate adapter ID.")
    base_model_name_or_path: str
    base_model_hash: Optional[str] = None
    adapter_hash: Optional[str] = None
    adapter_path: Optional[str] = None
    dataset_hash: Optional[str] = None
    benchmark_hash: Optional[str] = None
    benchmark_version: str = "1.0.0"
    status: ChampionStatus = ChampionStatus.ACTIVE
    overall_score: float = Field(..., ge=0.0, le=1.0)
    dimension_scores: Dict[str, float] = Field(default_factory=dict)
    promotion_decision: Optional[PromotionDecision] = None
    approved_by: Optional[str] = None
    previous_champion_version: Optional[str] = None
    promoted_at_utc: str = Field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )
    created_at_utc: str = Field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )
    metadata: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("version", "model_id")
    @classmethod
    def validate_safe_id(cls, v: str) -> str:
        """Reject path traversal tokens and invalid characters."""
        if not re.match(r"^[a-zA-Z0-9_.-]+$", v):
            raise SecurityViolationError(
                f"Invalid identifier '{v}'. Must contain only alphanumeric characters, dots, underscores, or hyphens."
            )
        if ".." in v or "/" in v or "\\" in v:
            raise SecurityViolationError(f"Directory traversal detected in identifier: '{v}'")
        return v


class ModelRegistryManifest(BaseModel):
    """Complete versioned registry manifest."""
    manifest_version: str = "1.0.0"
    active_champion_version: Optional[str] = None
    canary_version: Optional[str] = None
    pending_activation: Optional[Dict[str, Optional[str]]] = Field(
        default=None,
        description="Set while the pointer is being switched; a leftover value means the switch was interrupted.",
    )
    versions: Dict[str, ChampionVersion] = Field(default_factory=dict)
    rollback_history: List[RollbackEvent] = Field(default_factory=list)
    last_updated_utc: str = Field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )


class ActiveChampionPointer(BaseModel):
    """Pointer descriptor referencing the active champion version."""
    active_version: str
    model_id: str
    adapter_path: Optional[str] = None
    updated_at_utc: str = Field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
    )


def artifact_sha256(adapter_path: Union[str, Path]) -> str:
    """Digest used to bind an adapter artifact to its evaluation and registry record."""
    path = Path(adapter_path)
    if path.is_symlink():
        raise ArtifactIntegrityError(f"Adapter artifact '{path}' is a symlink.")
    if path.is_file():
        with open(path, "rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    if not path.is_dir():
        raise ArtifactIntegrityError(f"Adapter artifact not found: '{path}'.")
    entries = []
    for item in sorted(path.rglob("*"), key=lambda p: p.relative_to(path).as_posix()):
        if item.is_symlink():
            raise ArtifactIntegrityError(f"Adapter artifact contains a symlink: '{item}'.")
        if item.is_file():
            with open(item, "rb") as stream:
                entries.append(f"{item.relative_to(path).as_posix()}\0{hashlib.file_digest(stream, 'sha256').hexdigest()}")
    if not entries:
        raise ArtifactIntegrityError(f"Adapter artifact directory '{path}' is empty.")
    return hashlib.sha256("\n".join(entries).encode("utf-8")).hexdigest()


class EvidenceNotVerifiedError(ModelRegistryError):
    """Raised by an evidence verifier when a report cannot be trusted to support activation."""
    pass


def activation_disabled(report: EvaluationReport) -> None:
    """Default evidence verifier: no evaluation boundary exists yet, so nothing can activate."""
    raise EvidenceNotVerifiedError(
        "real activation is disabled until evaluation reports can be verified against run records"
    )


# ============================================================================
# Versioned Model Registry Engine
# ============================================================================

class ModelRegistry:
    """Manages versioned model storage, champion pointer governance, and rollback."""

    def __init__(
        self,
        registry_dir: Union[str, Path] = "models/registry",
        champion_dir: Union[str, Path] = "models/champion",
        policy: Optional[PromotionPolicy] = None,
        repair: bool = False,
        evidence_verifier: Optional[Callable[[EvaluationReport], None]] = None,
    ) -> None:
        """Open a registry. Inconsistent state fails closed unless ``repair=True``, which only allows
        ``repair_pointer()`` to run; every mutation still re-verifies under the lock."""
        self.registry_dir = Path(registry_dir).resolve()
        self.champion_dir = Path(champion_dir).resolve()
        self.manifest_file = self.registry_dir / "registry_manifest.json"
        self.pointer_file = self.champion_dir / "active_champion.json"
        self.lock_file = self.registry_dir / ".registry.lock"
        self.records_dir = self.registry_dir / "evaluations"
        self.policy = policy or PromotionPolicy()
        # Report fields are caller-supplied, so by default no report can activate a candidate.
        # Sprint 41 replaces this default with verification against imported run records.
        self.evidence_verifier = evidence_verifier or activation_disabled

        if repair and not self.manifest_file.is_file():
            raise RegistryCorruptionError("Repair requires an existing registry manifest.")
        self.registry_dir.mkdir(parents=True, exist_ok=True)
        self.champion_dir.mkdir(parents=True, exist_ok=True)

        self._manifest = self._load_manifest(create=not repair)
        if not repair:
            self._verify_pointer(self._manifest)

    # ------------------------------------------------------------------------
    # Locking, Consistency & Artifact Integrity
    # ------------------------------------------------------------------------

    @contextmanager
    def _mutation(self) -> Iterator[ModelRegistryManifest]:
        """Hold the exclusive lock, reload state from disk and clear a crash-leftover canary."""
        try:
            create_lock(self.lock_file, "model registry mutation")
        except (FileExistsError, PermissionError):  # Windows: a lock being deleted raises EACCES
            raise RegistryLockedError(
                f"Registry is locked by another operation ('{self.lock_file}'). "
                "If no NOVA process is running, run `nova doctor locks --fix` to clear a stale lock."
            )
        try:
            manifest = self._load_manifest()
            self._verify_pointer(manifest)
            self._manifest = manifest
            if manifest.canary_version is not None:
                # Mutations are serialized by the lock, so a canary left here came from an interrupted run.
                manifest.canary_version = None
                self._save_manifest(manifest)
            yield manifest
        finally:
            self.lock_file.unlink(missing_ok=True)

    def _read_pointer(self) -> Optional[ActiveChampionPointer]:
        if not self.pointer_file.exists():
            return None
        try:
            with open(self.pointer_file, "r", encoding="utf-8") as f:
                return ActiveChampionPointer.model_validate(json.load(f))
        except Exception as e:
            raise RegistryCorruptionError(f"Failed to read active champion pointer '{self.pointer_file}': {e}")

    def _verify_pointer(self, manifest: ModelRegistryManifest) -> None:
        """Fail closed when the pointer file and the manifest disagree."""
        if manifest.pending_activation is not None:
            raise RegistryCorruptionError(
                f"An activation {manifest.pending_activation} was interrupted. Run repair_pointer() to restore "
                "the previous active champion."
            )
        pointer = self._read_pointer()
        active = manifest.active_champion_version
        if active is None:
            if pointer is not None:
                raise RegistryCorruptionError(
                    "Active champion pointer exists but the manifest has no active champion. Run repair_pointer()."
                )
            return
        if active not in manifest.versions:
            raise RegistryCorruptionError(f"Manifest names active champion '{active}' which is not registered.")
        version = manifest.versions[active]
        if (pointer is None or pointer.active_version != active or pointer.model_id != version.model_id
                or pointer.adapter_path != version.adapter_path):
            raise RegistryCorruptionError(
                f"Active champion pointer does not match manifest version '{active}'. Run repair_pointer()."
            )

    def repair_pointer(self) -> Optional[ActiveChampionPointer]:
        """Rewrite the pointer from the manifest, which is the source of truth."""
        try:
            create_lock(self.lock_file, "model registry repair")
        except (FileExistsError, PermissionError):  # Windows: a lock being deleted raises EACCES
            raise RegistryLockedError(f"Registry is locked by another operation ('{self.lock_file}').")
        try:
            manifest = self._load_manifest(create=False)
            self._manifest = manifest
            if manifest.pending_activation is not None:
                self._revert_activation(manifest, "interrupted activation reverted by repair_pointer()")
                return self._read_pointer()
            active = manifest.active_champion_version
            if active is None:
                if self.pointer_file.exists():
                    raise RegistryCorruptionError("No active champion in registry. Existing pointer preserved.")
                return None
            if active not in manifest.versions:
                raise RegistryCorruptionError(f"Manifest names active champion '{active}' which is not registered.")
            self._update_pointer_file(active)
            return self._read_pointer()
        finally:
            self.lock_file.unlink(missing_ok=True)

    # ------------------------------------------------------------------------
    # Evaluation Run Records (Sprint 41): reproducibility evidence, not an activation key
    # ------------------------------------------------------------------------

    def import_evaluation(
        self, record_path: Union[str, Path], dataset_dir: Union[str, Path], model_name: str,
    ) -> EvaluationReport:
        """Verify a run record against the frozen split and pinned inputs, store it and return its report.

        A record proves that its stored predictions score as stated on the pinned split with the pinned
        base and choice tokens. It does not prove a model produced those predictions: anyone who can write
        a record can recompute its digest. Records therefore never enable activation on their own.
        """
        record = verify_record(load_record(record_path), dataset_dir)
        self.records_dir.mkdir(parents=True, exist_ok=True)
        target = self.records_dir / f"{record['run_id']}.json"
        data = record_bytes(record)
        fd, staging = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".staging", dir=self.records_dir)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            try:
                os.link(staging, target)  # never replaces an existing record
            except FileExistsError:
                if target.read_bytes() != data:
                    raise RunRecordError("A different record is already stored under this run id.")
        finally:
            Path(staging).unlink(missing_ok=True)
        return report_from_record(record, model_name)

    def verify_report_record(self, report: EvaluationReport) -> None:
        """Audit check: the report must equal a run record previously imported into this registry."""
        if report.evidence_source != "controlled_evaluation" or not report.report_id.startswith("eval_"):
            raise RunRecordError("Report does not reference an evaluation run record.")
        run_id = report.report_id[len("eval_"):]
        if not re.fullmatch(r"[0-9a-f]{24}", run_id):
            raise RunRecordError("Report does not reference an evaluation run record.")
        record = load_record(self.records_dir / f"{run_id}.json")
        if (type(record) is not dict or record.get("record_sha256") != record_digest(record)
                or record.get("run_id") != run_id):
            raise RunRecordError("Stored run record failed its integrity check.")
        base_profile(record.get("base"))  # a profile withdrawn since import fails the audit (Sprint 46)
        if not matches_report(record, report):
            raise RunRecordError("Report differs from its verified run record.")

    def _commit_activation(
        self,
        manifest: ModelRegistryManifest,
        from_version: Optional[str],
        to_version: str,
        finalize: Callable[[ModelRegistryManifest], None],
        kind: str,
    ) -> None:
        """Switch the pointer with a recoverable journal: intent, pointer, then final manifest.

        If any write fails, the previous champion stays (or is restored as) the one active model.
        """
        manifest.pending_activation = {
            "kind": kind, "from": from_version, "to": to_version,
            "to_status": manifest.versions[to_version].status.value,
        }
        self._save_manifest(manifest)
        try:
            self._update_pointer_file(to_version)
            finalize(manifest)
            manifest.pending_activation = None
            self._save_manifest(manifest)
        except Exception:
            try:
                # Recover from the persisted intent, never a partially finalized object.
                self._manifest = self._load_manifest(create=False)
                self._revert_activation(self._manifest, "activation failed while writing; previous champion kept")
            except Exception:
                pass  # The journal on disk still records the intent; repair_pointer() completes the revert.
            raise

    def _revert_activation(self, manifest: ModelRegistryManifest, reason: str) -> None:
        pending = manifest.pending_activation or {}
        from_version, to_version = pending.get("from"), pending.get("to")
        kind = pending.get("kind")
        if (set(pending) != {"kind", "from", "to", "to_status"}
                or not from_version or not to_version or from_version == to_version
                or from_version != manifest.active_champion_version
                or from_version not in manifest.versions or to_version not in manifest.versions):
            raise RegistryCorruptionError("Incomplete or inconsistent activation journal. Repair stopped.")

        previous, target = manifest.versions[from_version], manifest.versions[to_version]
        valid_target = (
            (kind == "promotion" and target.status == ChampionStatus.CANARY
             and target.previous_champion_version == from_version)
            or (kind == "rollback" and target.status in (ChampionStatus.PREVIOUS, ChampionStatus.ROLLED_BACK))
        )
        if (previous.version != from_version or previous.status != ChampionStatus.ACTIVE
                or target.version != to_version or pending["to_status"] != target.status.value
                or not valid_target):
            raise RegistryCorruptionError("Activation journal conflicts with registry versions. Repair stopped.")

        self._verify_artifact(previous.adapter_path, previous.adapter_hash)
        if kind == "promotion":
            target.status = ChampionStatus.ARCHIVED
            target.metadata["interrupted_activation"] = reason
        manifest.rollback_history.append(RollbackEvent(
            from_version=str(to_version), to_version=str(from_version), reason=reason,
            triggered_by="registry_recovery", success=False, metadata={"pending": pending},
        ))
        manifest.pending_activation = None
        manifest.canary_version = None
        self._update_pointer_file(from_version)
        self._save_manifest(manifest)

    @staticmethod
    def _artifact_digest(adapter_path: str) -> str:
        """SHA-256 of an adapter file, or of every file in an adapter directory.

        A directory digest covers each regular file's relative path and SHA-256, so a changed
        ``adapter_config.json`` (or any other file the loader may read) changes the digest.
        Symlinks are refused because they can point outside the verified directory.
        """
        return artifact_sha256(adapter_path)

    def _verify_artifact(self, adapter_path: Optional[str], adapter_hash: Optional[str]) -> None:
        """Adapters must exist and match their recorded SHA-256. Base-only versions have no adapter_path."""
        if adapter_path is None:
            return
        if not adapter_hash:
            raise ArtifactIntegrityError(f"Adapter '{adapter_path}' has no recorded SHA-256.")
        actual = self._artifact_digest(adapter_path)
        if actual.lower() != adapter_hash.lower():
            raise ArtifactIntegrityError(
                f"Adapter '{adapter_path}' SHA-256 {actual} does not match recorded {adapter_hash}."
            )

    # ------------------------------------------------------------------------
    # Persistence & Atomic I/O
    # ------------------------------------------------------------------------

    def _load_manifest(self, *, create: bool = True) -> ModelRegistryManifest:
        """Load manifest from disk with schema validation and corruption fallback."""
        if create and not self.manifest_file.exists():
            manifest = ModelRegistryManifest()
            self._save_manifest(manifest)
            return manifest

        try:
            with open(self.manifest_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            return ModelRegistryManifest.model_validate(data)
        except Exception as e:
            raise RegistryCorruptionError(f"Failed to load registry manifest from '{self.manifest_file}': {e}")

    def _save_manifest(self, manifest: ModelRegistryManifest) -> None:
        """Persist manifest atomically using temporary file swap."""
        manifest.last_updated_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        temp_file = self.manifest_file.with_suffix(".tmp")
        try:
            with open(temp_file, "w", encoding="utf-8") as f:
                json.dump(manifest.model_dump(mode="json"), f, indent=2)
            # Atomic replace
            os.replace(temp_file, self.manifest_file)
            self._manifest = manifest
        except Exception as e:
            if temp_file.exists():
                temp_file.unlink(missing_ok=True)
            raise ModelRegistryError(f"Failed to atomically persist registry manifest: {e}")

    def _update_pointer_file(self, active_version: str) -> None:
        """Atomically update active champion pointer descriptor."""
        if active_version not in self._manifest.versions:
            raise VersionNotFoundError(f"Cannot point active champion to nonexistent version '{active_version}'.")

        version_obj = self._manifest.versions[active_version]
        pointer = ActiveChampionPointer(
            active_version=active_version,
            model_id=version_obj.model_id,
            adapter_path=version_obj.adapter_path,
        )

        temp_file = self.pointer_file.with_suffix(".tmp")
        try:
            with open(temp_file, "w", encoding="utf-8") as f:
                json.dump(pointer.model_dump(mode="json"), f, indent=2)
            os.replace(temp_file, self.pointer_file)
        except Exception as e:
            if temp_file.exists():
                temp_file.unlink(missing_ok=True)
            raise ChampionPointerError(f"Failed to atomically update active champion pointer: {e}")

    # ------------------------------------------------------------------------
    # Version Registration & Initial Baseline
    # ------------------------------------------------------------------------

    def register_initial_champion(
        self,
        model_id: str,
        base_model_name_or_path: str,
        overall_score: float,
        dimension_scores: Optional[Dict[str, float]] = None,
        base_model_hash: Optional[str] = None,
        adapter_hash: Optional[str] = None,
        adapter_path: Optional[str] = None,
        benchmark_hash: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> ChampionVersion:
        """Register the initial baseline champion (v1) and set active pointer."""
        with self._mutation() as manifest:
            if manifest.versions:
                raise ModelRegistryError("Registry already has versions; the initial champion can only be registered once.")
            self._verify_artifact(adapter_path, adapter_hash)
            return self._register_initial(
                model_id, base_model_name_or_path, overall_score, dimension_scores, base_model_hash,
                adapter_hash, adapter_path, benchmark_hash, metadata,
            )

    def _register_initial(
        self,
        model_id: str,
        base_model_name_or_path: str,
        overall_score: float,
        dimension_scores: Optional[Dict[str, float]],
        base_model_hash: Optional[str],
        adapter_hash: Optional[str],
        adapter_path: Optional[str],
        benchmark_hash: Optional[str],
        metadata: Optional[Dict[str, Any]],
    ) -> ChampionVersion:
        version_str = "v1"
        dim_scores = dimension_scores or {}

        champion_v1 = ChampionVersion(
            version=version_str,
            model_id=model_id,
            base_model_name_or_path=base_model_name_or_path,
            base_model_hash=base_model_hash,
            adapter_hash=adapter_hash,
            adapter_path=adapter_path,
            benchmark_hash=benchmark_hash,
            status=ChampionStatus.ACTIVE,
            overall_score=overall_score,
            dimension_scores=dim_scores,
            previous_champion_version=None,
            metadata=metadata or {},
        )

        manifest = self._manifest
        manifest.versions[version_str] = champion_v1
        manifest.active_champion_version = version_str
        manifest.canary_version = None

        self._save_manifest(manifest)
        self._update_pointer_file(version_str)
        return champion_v1

    # ------------------------------------------------------------------------
    # Canary Promotion & Health Probe
    # ------------------------------------------------------------------------

    async def probe_canary_health(
        self,
        candidate_model_id: str,
        adapter_path: Optional[str] = None,
        health_check_fn: Optional[Callable[[str, Optional[str]], Any]] = None,
    ) -> CanaryProbeResult:
        """Execute a local runtime health check probe on a canary candidate."""
        start_time = datetime.datetime.now(datetime.timezone.utc)
        try:
            if health_check_fn:
                res = health_check_fn(candidate_model_id, adapter_path)
                if asyncio.iscoroutine(res):
                    await res
            
            duration_ms = (datetime.datetime.now(datetime.timezone.utc) - start_time).total_seconds() * 1000.0
            return CanaryProbeResult(
                version=candidate_model_id,
                passed=True,
                latency_ms=duration_ms,
                sample_prompt="Health Probe Check",
                sample_response="OK",
            )
        except Exception as e:
            duration_ms = (datetime.datetime.now(datetime.timezone.utc) - start_time).total_seconds() * 1000.0
            return CanaryProbeResult(
                version=candidate_model_id,
                passed=False,
                latency_ms=duration_ms,
                error_message=str(e),
            )

    async def promote_candidate(
        self,
        candidate_id: str,
        base_model_name_or_path: str,
        comparison: CandidateComparisonReport,
        promotion_decision: PromotionDecision,
        adapter_path: Optional[str] = None,
        adapter_hash: Optional[str] = None,
        dataset_hash: Optional[str] = None,
        health_check_fn: Optional[Callable[[str, Optional[str]], Any]] = None,
        auto_canary: bool = True,
        metadata: Optional[Dict[str, Any]] = None,
        approved_by: Optional[str] = None,
    ) -> ChampionVersion:
        """Promote a candidate to champion status through policy verification and canary checks.

        The registry recomputes the decision from ``comparison`` with its own policy, binds it to the
        current active champion, requires a named approver and verifies the adapter artifact.
        """
        if not promotion_decision.is_promoted or promotion_decision.verdict != PromotionVerdict.PROMOTABLE:
            raise ModelRegistryError(
                f"Cannot promote candidate '{candidate_id}': decision verdict is '{promotion_decision.verdict.value}'."
            )
        if not isinstance(approved_by, str) or not approved_by.strip():
            raise PromotionControlError(
                f"Cannot promote candidate '{candidate_id}': a named approver (approved_by) is required."
            )
        if (metadata or {}).get("experimental"):
            raise PromotionControlError(
                f"Cannot promote candidate '{candidate_id}': experimental adapters are never promoted."
            )
        with self._mutation() as manifest:
            return await self._promote_locked(
                manifest, candidate_id, base_model_name_or_path, comparison, promotion_decision,
                adapter_path, adapter_hash, dataset_hash, health_check_fn, auto_canary, metadata,
                approved_by.strip(),
            )

    async def _promote_locked(
        self,
        manifest: ModelRegistryManifest,
        candidate_id: str,
        base_model_name_or_path: str,
        comparison: CandidateComparisonReport,
        promotion_decision: PromotionDecision,
        adapter_path: Optional[str],
        adapter_hash: Optional[str],
        dataset_hash: Optional[str],
        health_check_fn: Optional[Callable[[str, Optional[str]], Any]],
        auto_canary: bool,
        metadata: Optional[Dict[str, Any]],
        approved_by: str,
    ) -> ChampionVersion:
        prev_version = manifest.active_champion_version
        if not prev_version or prev_version not in manifest.versions:
            raise PromotionControlError("Cannot promote without a registered active champion to compare against.")
        active_model = manifest.versions[prev_version].model_id

        binding: List[str] = []
        if comparison.candidate_model != candidate_id:
            binding.append(f"comparison candidate '{comparison.candidate_model}' != '{candidate_id}'")
        if comparison.champion_model != active_model:
            binding.append(f"comparison champion '{comparison.champion_model}' != active champion '{active_model}'")
        if promotion_decision.candidate_model != candidate_id:
            binding.append(f"decision candidate '{promotion_decision.candidate_model}' != '{candidate_id}'")
        if promotion_decision.champion_model != active_model:
            binding.append(f"decision champion '{promotion_decision.champion_model}' != active champion '{active_model}'")
        if promotion_decision.benchmark_hash != comparison.benchmark_hash:
            binding.append("decision benchmark hash differs from the comparison")
        if binding:
            raise PromotionControlError(
                f"Promotion decision is not bound to this candidate and the current champion: {'; '.join(binding)}."
            )

        if adapter_path is not None:
            evaluated = comparison.candidate_report.model_artifact_sha256
            if not evaluated or not adapter_hash or evaluated.lower() != adapter_hash.lower():
                binding.append("candidate report was not produced from this adapter (model_artifact_sha256 differs)")
        active_hash = manifest.versions[prev_version].adapter_hash
        if manifest.versions[prev_version].adapter_path is not None:
            champ_eval = comparison.champion_report.model_artifact_sha256
            if not champ_eval or not active_hash or champ_eval.lower() != active_hash.lower():
                binding.append("champion report was not produced from the active champion's adapter")
        for side, report in (("candidate", comparison.candidate_report), ("champion", comparison.champion_report)):
            try:
                self.evidence_verifier(report)
            except EvidenceNotVerifiedError as e:
                binding.append(f"{side} report is not backed by verified evidence ({e})")
        if binding:
            raise PromotionControlError(
                f"Promotion decision is not bound to this candidate and the current champion: {'; '.join(binding)}."
            )

        recomputed = PromotionEngine(self.policy).evaluate(comparison)
        if not recomputed.is_promoted:
            raise PromotionControlError(
                f"Registry policy '{self.policy.policy_name}' does not promote '{candidate_id}': "
                f"{recomputed.verdict.value}. " + " ".join(recomputed.rejection_reasons)
            )
        self._verify_artifact(adapter_path, adapter_hash)

        # Allocate next sequential version
        next_ver_num = len(manifest.versions) + 1
        new_version_str = f"v{next_ver_num}"

        # 1. Canary Health Probe Phase
        if auto_canary:
            manifest.canary_version = new_version_str
            self._save_manifest(manifest)

            probe = await self.probe_canary_health(candidate_id, adapter_path, health_check_fn)
            if not probe.passed:
                manifest.canary_version = None
                self._save_manifest(manifest)
                raise CanaryProbeError(
                    f"Canary promotion health check failed for candidate '{candidate_id}': {probe.error_message}"
                )

        # 2. Create the new ChampionVersion entry (CANARY until the pointer switch commits)
        cand_rep = comparison.candidate_report
        dim_scores = {k: v.score for k, v in cand_rep.dimension_scores.items()}

        new_champion = ChampionVersion(
            version=new_version_str,
            model_id=candidate_id,
            base_model_name_or_path=base_model_name_or_path,
            adapter_hash=adapter_hash,
            adapter_path=adapter_path,
            dataset_hash=dataset_hash,
            benchmark_hash=comparison.benchmark_hash,
            status=ChampionStatus.CANARY,
            overall_score=cand_rep.overall_score,
            dimension_scores=dim_scores,
            promotion_decision=recomputed,
            approved_by=approved_by,
            previous_champion_version=prev_version,
            metadata={**(metadata or {}), "evaluation_binding": {
                "comparison_id": comparison.comparison_id,
                "candidate_report_id": cand_rep.report_id,
                "champion_report_id": comparison.champion_report.report_id,
            }},
        )

        # Re-verify immediately before the activation write: the canary probe may have taken time.
        self._verify_artifact(adapter_path, adapter_hash)
        manifest.versions[new_version_str] = new_champion
        manifest.canary_version = None

        def finalize(m: ModelRegistryManifest) -> None:
            m.versions[prev_version].status = ChampionStatus.PREVIOUS
            m.versions[new_version_str].status = ChampionStatus.ACTIVE
            m.active_champion_version = new_version_str

        self._commit_activation(manifest, prev_version, new_version_str, finalize, "promotion")
        return manifest.versions[new_version_str]

    # ------------------------------------------------------------------------
    # Rollback Engine
    # ------------------------------------------------------------------------

    def rollback(
        self,
        to_version: Optional[str] = None,
        reason: str = "Manual or automated rollback triggered due to runtime regression",
        triggered_by: str = "system_operator",
        allow_rolled_back: bool = False,
    ) -> ChampionVersion:
        """Roll back active champion to previous known-good version (or specified version).

        Refuses a target that was itself rolled back unless ``allow_rolled_back`` is set, and
        re-verifies the target's adapter artifact before switching the pointer.
        """
        with self._mutation() as manifest:
            return self._rollback_locked(manifest, to_version, reason, triggered_by, allow_rolled_back)

    def _rollback_locked(
        self,
        manifest: ModelRegistryManifest,
        to_version: Optional[str],
        reason: str,
        triggered_by: str,
        allow_rolled_back: bool,
    ) -> ChampionVersion:
        current_active = manifest.active_champion_version

        if not current_active or current_active not in manifest.versions:
            raise ChampionPointerError("No active champion version currently registered to roll back from.")

        current_champ = manifest.versions[current_active]

        # Determine target version
        target_version = to_version or current_champ.previous_champion_version
        if not target_version:
            raise NoPreviousChampionError(
                f"Cannot roll back from version '{current_active}': No previous champion version exists in lineage."
            )

        if target_version not in manifest.versions:
            raise VersionNotFoundError(f"Target rollback version '{target_version}' does not exist in registry.")

        if target_version == current_active:
            raise ModelRegistryError(f"Target rollback version '{target_version}' is already the active champion.")

        target = manifest.versions[target_version]
        refusal: Optional[ModelRegistryError] = None
        if target.status not in (ChampionStatus.PREVIOUS, ChampionStatus.ROLLED_BACK):
            refusal = ModelRegistryError(f"Version '{target_version}' is not a former champion.")
        elif target.status == ChampionStatus.ROLLED_BACK and not allow_rolled_back:
            refusal = ModelRegistryError(
                f"Target version '{target_version}' was rolled back earlier; pass allow_rolled_back=True to restore it."
            )
        else:
            try:
                self._verify_artifact(target.adapter_path, target.adapter_hash)
            except ArtifactIntegrityError as e:
                refusal = e
        if refusal is not None:
            manifest.rollback_history.append(RollbackEvent(
                from_version=current_active, to_version=target_version, reason=reason,
                triggered_by=triggered_by, success=False, metadata={"refused": str(refusal)},
            ))
            self._save_manifest(manifest)
            raise refusal

        def finalize(m: ModelRegistryManifest) -> None:
            m.versions[current_active].status = ChampionStatus.ROLLED_BACK
            m.versions[target_version].status = ChampionStatus.ACTIVE
            m.rollback_history.append(RollbackEvent(
                from_version=current_active, to_version=target_version, reason=reason,
                triggered_by=triggered_by, success=True,
            ))
            m.active_champion_version = target_version
            m.canary_version = None

        self._commit_activation(manifest, current_active, target_version, finalize, "rollback")
        return manifest.versions[target_version]

    def rollback_champion(
        self,
        to_version: Optional[str] = None,
        reason: str = "Automated rollback triggered due to canary metric degradation",
        triggered_by: str = "canary_probe_monitor",
        allow_rolled_back: bool = False,
    ) -> ChampionVersion:
        """Alias for rollback() specifically designated for automated canary rollback orchestration."""
        return self.rollback(to_version=to_version, reason=reason, triggered_by=triggered_by,
                             allow_rolled_back=allow_rolled_back)

    # ------------------------------------------------------------------------
    # Getters & Queries
    # ------------------------------------------------------------------------

    def get_active_champion(self) -> ChampionVersion:
        """Retrieve the currently active champion version."""
        manifest = self._manifest
        if not manifest.active_champion_version or manifest.active_champion_version not in manifest.versions:
            raise ChampionPointerError("No active champion version found in registry manifest.")
        return manifest.versions[manifest.active_champion_version]

    def get_version(self, version: str) -> ChampionVersion:
        """Retrieve a specific champion version by version ID."""
        if version not in self._manifest.versions:
            raise VersionNotFoundError(f"Champion version '{version}' not found in registry.")
        return self._manifest.versions[version]

    def list_versions(self) -> List[ChampionVersion]:
        """List all champion versions in chronological order."""
        return list(self._manifest.versions.values())

    def get_rollback_history(self) -> List[RollbackEvent]:
        """Retrieve all historical rollback events."""
        return list(self._manifest.rollback_history)
