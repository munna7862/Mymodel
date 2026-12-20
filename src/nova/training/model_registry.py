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
    ) -> None:
        self.registry_dir = Path(registry_dir).resolve()
        self.champion_dir = Path(champion_dir).resolve()
        self.manifest_file = self.registry_dir / "registry_manifest.json"
        self.pointer_file = self.champion_dir / "active_champion.json"
        self.lock_file = self.registry_dir / ".registry.lock"
        self.policy = policy or PromotionPolicy()

        self.registry_dir.mkdir(parents=True, exist_ok=True)
        self.champion_dir.mkdir(parents=True, exist_ok=True)

        self._manifest = self._load_manifest()
        self._verify_pointer(self._manifest)

    # ------------------------------------------------------------------------
    # Locking, Consistency & Artifact Integrity
    # ------------------------------------------------------------------------

    @contextmanager
    def _mutation(self) -> Iterator[ModelRegistryManifest]:
        """Hold the exclusive lock, reload state from disk and clear a crash-leftover canary."""
        try:
            fd = os.open(self.lock_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            raise RegistryLockedError(
                f"Registry is locked by another operation ('{self.lock_file}'). "
                "If no NOVA process is running, the lock is stale from a crash; remove it after checking."
            )
        try:
            os.write(fd, str(os.getpid()).encode("ascii"))
            os.close(fd)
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
            fd = os.open(self.lock_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            raise RegistryLockedError(f"Registry is locked by another operation ('{self.lock_file}').")
        try:
            os.close(fd)
            manifest = self._load_manifest()
            self._manifest = manifest
            active = manifest.active_champion_version
            if active is None:
                self.pointer_file.unlink(missing_ok=True)
                return None
            if active not in manifest.versions:
                raise RegistryCorruptionError(f"Manifest names active champion '{active}' which is not registered.")
            self._update_pointer_file(active)
            return self._read_pointer()
        finally:
            self.lock_file.unlink(missing_ok=True)

    @staticmethod
    def _artifact_digest(adapter_path: str) -> str:
        path = Path(adapter_path)
        target = path / "adapter_model.safetensors" if path.is_dir() else path
        if not target.is_file():
            raise ArtifactIntegrityError(f"Adapter artifact not found: '{target}'.")
        with open(target, "rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()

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

    def _load_manifest(self) -> ModelRegistryManifest:
        """Load manifest from disk with schema validation and corruption fallback."""
        if not self.manifest_file.exists():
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

        # 2. Update statuses of previous champion
        if prev_version and prev_version in manifest.versions:
            manifest.versions[prev_version].status = ChampionStatus.PREVIOUS

        # 3. Create new ChampionVersion entry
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
            status=ChampionStatus.ACTIVE,
            overall_score=cand_rep.overall_score,
            dimension_scores=dim_scores,
            promotion_decision=recomputed,
            approved_by=approved_by,
            previous_champion_version=prev_version,
            metadata=metadata or {},
        )

        manifest.versions[new_version_str] = new_champion
        manifest.active_champion_version = new_version_str
        manifest.canary_version = None

        self._save_manifest(manifest)
        self._update_pointer_file(new_version_str)
        return new_champion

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
        if target.status == ChampionStatus.ROLLED_BACK and not allow_rolled_back:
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

        # Update version statuses
        current_champ.status = ChampionStatus.ROLLED_BACK
        restored_champ = manifest.versions[target_version]
        restored_champ.status = ChampionStatus.ACTIVE

        # Record rollback event
        rb_event = RollbackEvent(
            from_version=current_active,
            to_version=target_version,
            reason=reason,
            triggered_by=triggered_by,
            success=True,
        )
        manifest.rollback_history.append(rb_event)
        manifest.active_champion_version = target_version
        manifest.canary_version = None

        self._save_manifest(manifest)
        self._update_pointer_file(target_version)
        return restored_champ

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
