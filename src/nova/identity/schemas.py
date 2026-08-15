"""Strict Pydantic schemas for Agent Identity configuration."""

from typing import Any, Dict, List
from pydantic import BaseModel, ConfigDict, Field, field_validator


class Principle(BaseModel):
    """Immutable fundamental principle governing agent decisions and behavior."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(..., min_length=1, description="Unique identifier for the principle (e.g. P01).")
    name: str = Field(..., min_length=1, description="Human-readable title of the principle.")
    statement: str = Field(..., min_length=5, description="Core normative directive statement.")
    priority: int = Field(default=1, ge=1, le=10, description="Priority ranking (1 is highest).")


class Trait(BaseModel):
    """Immutable cognitive drive or character trait."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(..., min_length=1, description="Trait name (e.g. Analytical).")
    description: str = Field(..., min_length=5, description="Operational definition of the trait.")
    weight: float = Field(default=1.0, ge=0.0, le=1.0, description="Relative influence weight [0.0 - 1.0].")


class CommunicationStyle(BaseModel):
    """Immutable communication and formatting guidelines."""

    model_config = ConfigDict(frozen=True)

    tone: str = Field(..., min_length=1, description="Overall conversational tone.")
    verbosity_preference: str = Field(
        default="Concise yet comprehensive",
        description="Target verbosity balance.",
    )
    rules: List[str] = Field(
        default_factory=list,
        description="Explicit communication and formatting rules.",
    )


class UncertaintyPolicy(BaseModel):
    """Immutable policy for handling ambiguity, unknowns, and low-confidence domains."""

    model_config = ConfigDict(frozen=True)

    calibration_standard: str = Field(
        ...,
        min_length=1,
        description="Standard for calibration (e.g. Explicit confidence levels).",
    )
    fallback_behavior: str = Field(
        ...,
        min_length=5,
        description="Default action when facts or bounds are unknown.",
    )
    rules: List[str] = Field(
        default_factory=list,
        description="Specific behavioral rules for uncertain contexts.",
    )


class IdentityConfig(BaseModel):
    """Complete, immutable Identity Specification for Project NOVA."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(..., min_length=1, description="Agent identity name.")
    version: str = Field(..., min_length=1, description="Identity configuration semantic version.")
    description: str = Field(..., min_length=5, description="High-level identity description.")
    principles: List[Principle] = Field(
        ...,
        min_length=1,
        description="List of stable core principles.",
    )
    traits: List[Trait] = Field(
        default_factory=list,
        description="Cognitive traits and behavioral drives.",
    )
    communication_style: CommunicationStyle = Field(
        ...,
        description="Communication and stylistic parameters.",
    )
    uncertainty_policy: UncertaintyPolicy = Field(
        ...,
        description="Directives for uncertainty and hallucination prevention.",
    )
    extra_metadata: Dict[str, Any] = Field(
        default_factory=dict,
        description="Optional auxiliary identity metadata.",
    )

    @field_validator("principles")
    @classmethod
    def validate_unique_principle_ids(cls, v: List[Principle]) -> List[Principle]:
        ids = [p.id for p in v]
        if len(ids) != len(set(ids)):
            raise ValueError("Principle IDs must be unique within identity configuration.")
        return sorted(v, key=lambda p: (p.priority, p.id))
