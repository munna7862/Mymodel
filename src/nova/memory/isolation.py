"""Database-level simulation isolation guardrails and contamination prevention."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence, Union
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from nova.memory.models import MemoryItem, MemoryItemCreate, MemoryItemUpdate, MemoryStatus

logger = logging.getLogger("nova.memory.isolation")


class SimulationContaminationError(ValueError):
    """Raised when a simulation record attempts to violate isolation boundaries or pose as verified factual memory."""

    pass


class SimulationStatus(str, Enum):
    """Explicit lifecycle status for counterfactual and dream simulations."""

    SIMULATION = "SIMULATION"
    HYPOTHESIS = "HYPOTHESIS"
    ARCHIVED = "ARCHIVED"


class SimulationRecord(BaseModel):
    """Domain model representing an isolated counterfactual or dream simulation memory."""

    model_config = ConfigDict(extra="forbid")

    dream_id: str = Field(default_factory=lambda: str(uuid4()), description="Unique identifier for the dream/simulation run.")
    title: str = Field(..., min_length=1, max_length=256, description="Title of the counterfactual scenario.")
    content: str = Field(..., min_length=1, description="Simulated scenario narrative or thought content.")
    parent_memory_refs: List[str] = Field(default_factory=list, description="IDs of parent factual/episodic memories providing lineage.")
    is_simulation: bool = Field(default=True, description="Hard simulation tag; must always be True.")
    status: str = Field(default="SIMULATION", description="Lifecycle state; must not be VERIFIED.")
    novelty_seed: Optional[str] = Field(default=None, description="Novelty prompt or seed used for generation.")
    tokens_consumed: int = Field(default=0, ge=0, description="Tokens consumed during simulation generation.")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when simulation was generated.",
    )
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Auxiliary sandbox state or simulation variables.")

    @field_validator("is_simulation")
    @classmethod
    def validate_simulation_flag(cls, v: bool) -> bool:
        if not v:
            raise SimulationContaminationError("SimulationRecord must have is_simulation=True.")
        return True

    @field_validator("status")
    @classmethod
    def validate_status_not_verified(cls, v: str) -> str:
        if v.upper() in ("VERIFIED", "FACT", "VERIFIED_FACT"):
            raise SimulationContaminationError(
                f"SimulationRecord cannot have status='{v}'. Simulations cannot be directly recorded as VERIFIED."
            )
        return v

    def to_memory_item_create(self) -> MemoryItemCreate:
        """Convert simulation record into a sanitized MemoryItemCreate payload with mandatory simulation metadata."""
        provenance = {
            "dream_id": self.dream_id,
            "parent_memory_refs": self.parent_memory_refs,
            "novelty_seed": self.novelty_seed,
            "tokens_consumed": self.tokens_consumed,
            "is_simulation": True,
            "simulation_status": self.status,
            **self.metadata,
        }
        return MemoryItemCreate(
            content=self.content,
            type="reflection",
            importance=0.4,
            confidence=0.3,
            provenance=provenance,
            source_type="simulation",
            source_id=self.dream_id,
            is_simulation=True,
            status=MemoryStatus.ACTIVE,
        )


class SimulationIsolationValidator:
    """Validator enforcing database-level and memory-level isolation rules for simulation records."""

    FORBIDDEN_SIMULATION_STATUSES: set[str] = {"VERIFIED", "FACT", "VERIFIED_FACT", "GROUND_TRUTH"}

    @classmethod
    def validate_create(cls, item: Union[MemoryItem, MemoryItemCreate, Dict[str, Any]]) -> None:
        """Validate a memory creation candidate for simulation contamination.

        Raises:
            SimulationContaminationError: If isolation rules are violated.
        """
        if isinstance(item, dict):
            is_sim = item.get("is_simulation", False)
            status_val = str(item.get("status", "")).upper()
            prov = item.get("provenance", {})
            source_type = str(item.get("source_type", "")).lower()
        elif isinstance(item, (MemoryItem, MemoryItemCreate)):
            is_sim = item.is_simulation
            status_val = item.status.value.upper() if hasattr(item.status, "value") else str(item.status).upper()
            prov = item.provenance or {}
            source_type = (item.source_type or "").lower()
        else:
            return

        # Check if item claims or is tagged as simulation
        prov_sim = prov.get("is_simulation", False) if isinstance(prov, dict) else False
        is_simulation = is_sim or prov_sim or source_type == "simulation"

        if is_simulation:
            # Rule 1: Simulation cannot be written as VERIFIED
            if status_val in cls.FORBIDDEN_SIMULATION_STATUSES:
                raise SimulationContaminationError(
                    f"Storage rejected: Record is tagged as simulation (is_simulation=True) but specifies forbidden status '{status_val}'. "
                    f"Simulations cannot be written directly as VERIFIED."
                )

            # Rule 2: If provenance contains verification status, verify it's not VERIFIED
            if isinstance(prov, dict):
                prov_ver = str(prov.get("verification_state", "")).upper()
                if prov_ver in cls.FORBIDDEN_SIMULATION_STATUSES:
                    raise SimulationContaminationError(
                        f"Storage rejected: Simulation provenance contains forbidden verification_state='{prov_ver}'."
                    )

    @classmethod
    def validate_update(
        cls,
        existing_item: MemoryItem,
        update_data: Union[MemoryItemUpdate, Dict[str, Any]],
    ) -> None:
        """Validate an update against an existing memory record.

        Prevents tampering that converts an existing simulation record into a verified fact without going through verification.

        Raises:
            SimulationContaminationError: If update violates isolation.
        """
        values = (
            update_data.model_dump(exclude_unset=True)
            if isinstance(update_data, MemoryItemUpdate)
            else update_data.copy()
        )

        target_is_sim = values.get("is_simulation", existing_item.is_simulation)
        target_status = values.get("status", existing_item.status)
        target_status_str = (
            target_status.value.upper()
            if hasattr(target_status, "value")
            else str(target_status).upper()
        )

        if existing_item.is_simulation:
            # Rule 3: Cannot strip is_simulation flag directly on existing simulation records
            if target_is_sim is False and values.get("is_simulation") is False:
                raise SimulationContaminationError(
                    f"Storage rejected: Cannot directly strip 'is_simulation' flag from existing simulation record {existing_item.id}."
                )

            # Rule 4: Cannot promote existing simulation record to VERIFIED directly
            if target_status_str in cls.FORBIDDEN_SIMULATION_STATUSES:
                raise SimulationContaminationError(
                    f"Storage rejected: Cannot update simulation record {existing_item.id} to status '{target_status_str}'."
                )

    @classmethod
    def filter_factual_memories(
        cls,
        memories: Sequence[MemoryItem],
        include_simulations: bool = False,
    ) -> List[MemoryItem]:
        """Filter a list of memories to exclude simulations by default.

        Args:
            memories: Input list of MemoryItems.
            include_simulations: If True, includes simulation records. If False (default), strictly filters them out.

        Returns:
            Filtered list of MemoryItems.
        """
        if include_simulations:
            return list(memories)

        filtered: List[MemoryItem] = []
        for m in memories:
            if m.is_simulation:
                continue
            if (m.source_type or "").lower() == "simulation":
                continue
            if isinstance(m.provenance, dict) and m.provenance.get("is_simulation", False):
                continue
            filtered.append(m)
        return filtered
