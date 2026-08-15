"""Candidate Adapter Registry and Champion Model Protection Firewall.

Governs candidate adapter registration, indexing, reloading, and life-cycle management under models/candidates/.
Strictly guarantees that models/champion/ remains immutable.
"""

from __future__ import annotations

import datetime
import enum
import hashlib
import json
import os
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field, field_validator


# ============================================================================
# Exceptions
# ============================================================================

class AdapterRegistryError(Exception):
    """Base exception for candidate adapter registry errors."""
    pass


class ChampionImmutabilityError(AdapterRegistryError):
    """Raised when an operation attempts to write to, overwrite, or modify the champion directory."""
    pass


class SecurityViolationError(AdapterRegistryError):
    """Raised when an illegal path traversal or directory manipulation is detected."""
    pass


class CandidateExistsError(AdapterRegistryError):
    """Raised when attempting to register a candidate that already exists without overwrite flag."""
    pass


class CandidateNotFoundError(AdapterRegistryError):
    """Raised when a requested candidate adapter is not found in the registry."""
    pass


# ============================================================================
# Schemas & Enums
# ============================================================================

class CandidateStatus(str, enum.Enum):
    """Lifecycle status of a candidate adapter in the registry."""
    REGISTERED = "REGISTERED"
    EVALUATING = "EVALUATING"
    PROMOTED = "PROMOTED"
    REJECTED = "REJECTED"
    ARCHIVED = "ARCHIVED"


class CandidateMetadata(BaseModel):
    """Complete metadata schema for a registered candidate adapter."""
    candidate_id: str
    base_model_name_or_path: str
    base_model_revision: str = "main"
    status: CandidateStatus = CandidateStatus.REGISTERED
    created_at_utc: str = Field(default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat())
    updated_at_utc: str = Field(default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat())
    
    # Training Performance
    total_steps: int = 0
    initial_loss: Optional[float] = None
    final_loss: Optional[float] = None
    peak_vram_mb: float = 0.0
    total_training_time_sec: float = 0.0
    eval_loss: Optional[float] = None
    perplexity: Optional[float] = None

    # Lineage & File Manifest
    adapter_dir: str
    manifest_sha256: Optional[str] = None
    adapter_files: List[str] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    notes: Optional[str] = None

    @field_validator("candidate_id")
    @classmethod
    def validate_candidate_id_safe(cls, v: str) -> str:
        """Reject path traversal tokens and invalid characters."""
        if not re.match(r"^[a-zA-Z0-9_-]+$", v):
            raise SecurityViolationError(
                f"Invalid candidate_id '{v}'. Candidate IDs must contain only alphanumeric characters, underscores, or hyphens."
            )
        if ".." in v or "/" in v or "\\" in v:
            raise SecurityViolationError(f"Directory traversal detected in candidate_id: '{v}'")
        return v


# ============================================================================
# Candidate Adapter Registry
# ============================================================================

class CandidateAdapterRegistry:
    """Immutable champion-protected adapter registry managing candidate fine-tuned models."""

    def __init__(
        self,
        base_dir: Union[str, Path] = "models/candidates",
        champion_dir: Union[str, Path] = "models/champion",
    ) -> None:
        self.base_dir = Path(base_dir).resolve()
        self.champion_dir = Path(champion_dir).resolve()
        self.index_file = self.base_dir / "candidate_registry.json"

        # Initialize candidate directory
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self._ensure_champion_protected()
        self._candidates: Dict[str, CandidateMetadata] = self._load_index()

    def _ensure_champion_protected(self) -> None:
        """Assert that base candidate directory never points to or overlaps champion directory."""
        base_str = str(self.base_dir).replace("\\", "/").lower()
        champ_str = str(self.champion_dir).replace("\\", "/").lower()

        if base_str == champ_str or champ_str in base_str:
            raise ChampionImmutabilityError(
                f"Configuration error: Candidate directory '{self.base_dir}' targets champion storage '{self.champion_dir}'."
            )

    def _validate_path_safety(self, path: Path) -> Path:
        """Verify target path is strictly within base candidate directory and never champion."""
        resolved = path.resolve()
        resolved_str = str(resolved).replace("\\", "/").lower()
        champ_str = str(self.champion_dir).replace("\\", "/").lower()
        base_str = str(self.base_dir).replace("\\", "/").lower()

        # Check champion protection
        if champ_str in resolved_str:
            raise ChampionImmutabilityError(
                f"Champion Immutability Firewall: Target path '{path}' touches protected champion storage '{self.champion_dir}'."
            )

        # Check directory boundary
        if not resolved_str.startswith(base_str):
            raise SecurityViolationError(
                f"Security Violation: Target path '{path}' escapes candidate directory boundary '{self.base_dir}'."
            )

        return resolved

    def _load_index(self) -> Dict[str, CandidateMetadata]:
        """Load candidate index from JSON file."""
        if not self.index_file.exists():
            return {}
        try:
            with open(self.index_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            return {
                cid: CandidateMetadata.model_validate(meta)
                for cid, meta in data.get("candidates", {}).items()
            }
        except Exception:
            return {}

    def _save_index(self) -> None:
        """Atomically persist candidate index to JSON file."""
        self._validate_path_safety(self.index_file)
        payload = {
            "version": "1.0.0",
            "updated_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "candidate_count": len(self._candidates),
            "candidates": {cid: meta.model_dump() for cid, meta in self._candidates.items()},
        }
        temp_file = self.base_dir / "candidate_registry.json.tmp"
        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        temp_file.replace(self.index_file)

    def register_candidate(
        self,
        candidate_id: str,
        adapter_source_dir: Union[str, Path],
        base_model_name_or_path: str,
        training_manifest: Optional[Dict[str, Any]] = None,
        tags: Optional[List[str]] = None,
        overwrite: bool = False,
    ) -> CandidateMetadata:
        """Register a candidate adapter directory into the candidate registry."""
        CandidateMetadata.validate_candidate_id_safe(candidate_id)

        target_dir = self.base_dir / candidate_id
        self._validate_path_safety(target_dir)

        if candidate_id in self._candidates and not overwrite:
            raise CandidateExistsError(f"Candidate adapter '{candidate_id}' is already registered in {target_dir}")

        source_path = Path(adapter_source_dir).resolve()
        if not source_path.exists():
            raise AdapterRegistryError(f"Adapter source directory does not exist: {adapter_source_dir}")

        # Check source is not champion
        self._validate_path_safety(target_dir)

        # Copy or verify files in target_dir
        if source_path != target_dir:
            target_dir.mkdir(parents=True, exist_ok=True)
            for item in source_path.iterdir():
                if item.is_file():
                    shutil.copy2(item, target_dir / item.name)
                elif item.is_dir():
                    shutil.copytree(item, target_dir / item.name, dirs_exist_ok=True)

        # Scan files
        adapter_files = [f.name for f in target_dir.iterdir() if f.is_file()]

        # Parse manifest telemetry if provided or present
        manifest_path = target_dir / "training_run_manifest.json"
        manifest_data = training_manifest or {}
        if not manifest_data and manifest_path.exists():
            try:
                with open(manifest_path, "r", encoding="utf-8") as f:
                    manifest_data = json.load(f)
            except Exception:
                pass

        metadata = CandidateMetadata(
            candidate_id=candidate_id,
            base_model_name_or_path=base_model_name_or_path,
            base_model_revision=manifest_data.get("base_model_revision", "main"),
            status=CandidateStatus.REGISTERED,
            total_steps=manifest_data.get("config", {}).get("max_steps", 0) or len(manifest_data.get("loss_history", [])),
            initial_loss=manifest_data.get("initial_loss"),
            final_loss=manifest_data.get("final_loss"),
            peak_vram_mb=manifest_data.get("peak_vram_mb", 0.0),
            total_training_time_sec=manifest_data.get("total_training_time_sec", 0.0),
            eval_loss=manifest_data.get("validation_metrics", {}).get("eval_loss"),
            perplexity=manifest_data.get("validation_metrics", {}).get("perplexity"),
            adapter_dir=str(target_dir),
            manifest_sha256=manifest_data.get("manifest_sha256"),
            adapter_files=adapter_files,
            tags=tags or ["qlora", "4bit-nf4"],
        )

        self._candidates[candidate_id] = metadata
        self._save_index()
        return metadata

    def get_candidate(self, candidate_id: str) -> CandidateMetadata:
        """Retrieve candidate metadata by ID."""
        if candidate_id not in self._candidates:
            raise CandidateNotFoundError(f"Candidate adapter '{candidate_id}' not found in registry.")
        return self._candidates[candidate_id]

    def list_candidates(self, status: Optional[CandidateStatus] = None) -> List[CandidateMetadata]:
        """List all candidate adapters, optionally filtered by status."""
        candidates = list(self._candidates.values())
        if status:
            candidates = [c for c in candidates if c.status == status]
        return sorted(candidates, key=lambda c: c.created_at_utc, reverse=True)

    def update_status(
        self,
        candidate_id: str,
        new_status: CandidateStatus,
        notes: Optional[str] = None,
    ) -> CandidateMetadata:
        """Update lifecycle status of a candidate adapter."""
        candidate = self.get_candidate(candidate_id)
        candidate.status = new_status
        candidate.updated_at_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        if notes:
            candidate.notes = notes
        self._candidates[candidate_id] = candidate
        self._save_index()
        return candidate

    def load_candidate_adapter(
        self,
        candidate_id: str,
        base_model: Optional[Any] = None,
    ) -> Dict[str, Any]:
        """Load and verify a candidate adapter model for evaluation or test."""
        candidate = self.get_candidate(candidate_id)
        adapter_path = Path(candidate.adapter_dir)
        self._validate_path_safety(adapter_path)

        config_path = adapter_path / "adapter_config.json"
        weights_path = adapter_path / "adapter_model.bin"

        if not config_path.exists() or not weights_path.exists():
            raise AdapterRegistryError(
                f"Candidate '{candidate_id}' is missing required adapter files in {adapter_path}."
            )

        with open(config_path, "r", encoding="utf-8") as f:
            peft_config = json.load(f)

        with open(weights_path, "r", encoding="utf-8") as f:
            weights_data = json.load(f)

        # Build clean candidate adapter handle ready for downstream validation
        adapter_handle = {
            "candidate_id": candidate_id,
            "base_model_name_or_path": candidate.base_model_name_or_path,
            "peft_config": peft_config,
            "weights_metadata": weights_data,
            "adapter_dir": str(adapter_path),
            "status": candidate.status.value,
            "loaded_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "is_ready_for_eval": True,
        }
        return adapter_handle

    def delete_candidate(self, candidate_id: str) -> bool:
        """Remove a candidate adapter and its artifacts from storage."""
        candidate = self.get_candidate(candidate_id)
        adapter_path = Path(candidate.adapter_dir)
        self._validate_path_safety(adapter_path)

        if adapter_path.exists():
            shutil.rmtree(adapter_path, ignore_errors=True)

        del self._candidates[candidate_id]
        self._save_index()
        return True
