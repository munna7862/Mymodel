"""Authoritative SQLite data models and Pydantic validation schemas for persistent memory."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class MemoryStatus(str, Enum):
    """Lifecycle states for authoritative persistent memory records."""

    ACTIVE = "ACTIVE"
    LOW_PRIORITY = "LOW_PRIORITY"
    CONSOLIDATED = "CONSOLIDATED"
    SUPERSEDED = "SUPERSEDED"
    CONTRADICTED = "CONTRADICTED"
    ARCHIVED = "ARCHIVED"


class MemoryType(str, Enum):
    """Standard categorized memory domains."""

    EPISODIC = "episodic"
    SEMANTIC = "semantic"
    PROCEDURAL = "procedural"
    WORKING = "working"
    CORE = "core"
    OBSERVATION = "observation"
    REFLECTION = "reflection"


class Base(DeclarativeBase):
    """Base declarative class for SQLite ORM models."""

    pass


class MemoryDBModel(Base):
    """SQLAlchemy ORM model mapping to authoritative 'memories' SQLite table."""

    __tablename__ = "memories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    importance: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=0.5,
        index=True,
    )
    confidence: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=1.0,
        index=True,
    )
    provenance_raw: Mapped[str] = mapped_column(
        "provenance",
        Text,
        nullable=False,
        default="{}",
    )
    source_type: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    source_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=MemoryStatus.ACTIVE.value,
        index=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    supersedes_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("memories.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    is_simulation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)

    # Relationships
    superseded_by: Mapped[list["MemoryDBModel"]] = relationship(
        "MemoryDBModel",
        backref=None,
        remote_side=[supersedes_id],
        foreign_keys=[supersedes_id],
    )

    __table_args__ = (
        CheckConstraint("importance >= 0.0 AND importance <= 1.0", name="chk_memory_importance_range"),
        CheckConstraint("confidence >= 0.0 AND confidence <= 1.0", name="chk_memory_confidence_range"),
        CheckConstraint("version >= 1", name="chk_memory_version_positive"),
        Index("ix_memories_status_type", "status", "type"),
        Index("ix_memories_importance_created", "importance", "created_at"),
    )

    @property
    def provenance(self) -> Dict[str, Any]:
        """Deserialize stored JSON provenance string."""
        try:
            return json.loads(self.provenance_raw) if self.provenance_raw else {}
        except Exception:
            return {"raw": self.provenance_raw}

    @provenance.setter
    def provenance(self, value: Optional[Dict[str, Any]]) -> None:
        """Serialize dictionary into provenance JSON text."""
        self.provenance_raw = json.dumps(value or {})


# Pydantic Schemas for Domain Boundaries and API Contracts


class MemoryItemCreate(BaseModel):
    """Schema for requesting creation of a new memory record."""

    content: str = Field(..., min_length=1, description="Primary text content of the memory.")
    type: str = Field(default=MemoryType.EPISODIC.value, description="Category/type of memory.")
    importance: float = Field(default=0.5, ge=0.0, le=1.0, description="Normalized importance weight (0.0 - 1.0).")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="Normalized confidence level (0.0 - 1.0).")
    provenance: Dict[str, Any] = Field(default_factory=dict, description="Metadata trace of origin, context, or derivation.")
    source_type: Optional[str] = Field(default=None, description="Origin entity type (e.g., 'user', 'agent', 'tool', 'system').")
    source_id: Optional[str] = Field(default=None, description="Unique ID of source message, event, or interaction.")
    is_simulation: bool = Field(default=False, description="Flag indicating whether memory was generated during a simulation/sandbox.")
    status: MemoryStatus = Field(default=MemoryStatus.ACTIVE, description="Initial lifecycle state.")

    @field_validator("content")
    @classmethod
    def validate_content_not_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Memory content cannot be empty or whitespace only.")
        return v.strip()


class MemoryItemUpdate(BaseModel):
    """Schema for modifying an existing memory record."""

    content: Optional[str] = Field(default=None, min_length=1, description="Updated memory text content.")
    type: Optional[str] = Field(default=None, description="Updated memory category.")
    importance: Optional[float] = Field(default=None, ge=0.0, le=1.0, description="Updated importance score.")
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0, description="Updated confidence score.")
    provenance: Optional[Dict[str, Any]] = Field(default=None, description="Updated provenance metadata dictionary.")
    source_type: Optional[str] = Field(default=None, description="Updated source type.")
    source_id: Optional[str] = Field(default=None, description="Updated source ID.")
    status: Optional[MemoryStatus] = Field(default=None, description="Updated lifecycle state.")
    is_simulation: Optional[bool] = Field(default=None, description="Updated simulation flag.")

    @field_validator("content")
    @classmethod
    def validate_content_not_blank(cls, v: Optional[str]) -> Optional[str]:
        if v is not None:
            if not v or not v.strip():
                raise ValueError("Memory content cannot be empty or whitespace only.")
            return v.strip()
        return v


class MemoryItem(BaseModel):
    """Authoritative memory domain entity with complete lifecycle, versioning, and provenance metadata."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()), description="Unique identifier (UUID).")
    type: str = Field(..., description="Memory classification/type.")
    content: str = Field(..., min_length=1, description="Memory text content.")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when memory was originally created.",
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when memory was last modified.",
    )
    importance: float = Field(default=0.5, ge=0.0, le=1.0, description="Importance score in range [0.0, 1.0].")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="Confidence score in range [0.0, 1.0].")
    provenance: Dict[str, Any] = Field(
        default_factory=dict,
        description="Provenance audit trail, sources, and context dictionary.",
    )
    source_type: Optional[str] = Field(default=None, description="Source classification (e.g., 'user', 'agent').")
    source_id: Optional[str] = Field(default=None, description="Identifier of the origin interaction.")
    status: MemoryStatus = Field(default=MemoryStatus.ACTIVE, description="Lifecycle status state.")
    version: int = Field(default=1, ge=1, description="Record revision version.")
    supersedes_id: Optional[str] = Field(default=None, description="ID of prior memory version this record supersedes.")
    is_simulation: bool = Field(default=False, description="Whether memory was derived in simulation mode.")

    model_config = ConfigDict(from_attributes=True)

    @field_validator("content")
    @classmethod
    def validate_content_not_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Memory content cannot be empty or whitespace only.")
        return v.strip()

    @classmethod
    def from_orm_model(cls, db_item: MemoryDBModel) -> "MemoryItem":
        """Convert a SQLAlchemy ORM database model instance into a validated domain MemoryItem."""
        return cls(
            id=db_item.id,
            type=db_item.type,
            content=db_item.content,
            created_at=db_item.created_at,
            updated_at=db_item.updated_at,
            importance=db_item.importance,
            confidence=db_item.confidence,
            provenance=db_item.provenance,
            source_type=db_item.source_type,
            source_id=db_item.source_id,
            status=MemoryStatus(db_item.status),
            version=db_item.version,
            supersedes_id=db_item.supersedes_id,
            is_simulation=db_item.is_simulation,
        )

    def to_orm_model(self) -> MemoryDBModel:
        """Convert this domain MemoryItem into a SQLAlchemy ORM model instance."""
        return MemoryDBModel(
            id=self.id,
            type=self.type,
            content=self.content,
            created_at=self.created_at,
            updated_at=self.updated_at,
            importance=self.importance,
            confidence=self.confidence,
            provenance_raw=json.dumps(self.provenance or {}),
            source_type=self.source_type,
            source_id=self.source_id,
            status=self.status.value if isinstance(self.status, MemoryStatus) else str(self.status),
            version=self.version,
            supersedes_id=self.supersedes_id,
            is_simulation=self.is_simulation,
        )


class OutboxStatus(str, Enum):
    """Lifecycle states for embedding synchronization outbox."""

    PENDING = "PENDING"
    PROCESSED = "PROCESSED"
    FAILED = "FAILED"


class OutboxAction(str, Enum):
    """Action type for embedding outbox synchronization."""

    UPSERT = "UPSERT"
    DELETE = "DELETE"


class EmbeddingOutboxDBModel(Base):
    """SQLAlchemy ORM model for asynchronous embedding outbox synchronization."""

    __tablename__ = "embedding_outbox"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    memory_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(32), nullable=False, default=OutboxAction.UPSERT.value)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default=OutboxStatus.PENDING.value, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )
    processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index("ix_outbox_status_created", "status", "created_at"),
    )


class EmbeddingOutboxItem(BaseModel):
    """Pydantic schema for embedding outbox record."""

    id: Optional[int] = Field(default=None, description="Outbox entry autoincrement ID.")
    memory_id: str = Field(..., description="Target memory record UUID.")
    action: OutboxAction = Field(default=OutboxAction.UPSERT, description="Synchronization action.")
    status: OutboxStatus = Field(default=OutboxStatus.PENDING, description="Current outbox status.")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), description="Creation timestamp.")
    processed_at: Optional[datetime] = Field(default=None, description="Processing timestamp.")
    error: Optional[str] = Field(default=None, description="Error trace if processing failed.")

    model_config = ConfigDict(from_attributes=True)

    @classmethod
    def from_orm_model(cls, db_item: EmbeddingOutboxDBModel) -> "EmbeddingOutboxItem":
        """Convert ORM model to domain Pydantic schema."""
        return cls(
            id=db_item.id,
            memory_id=db_item.memory_id,
            action=OutboxAction(db_item.action),
            status=OutboxStatus(db_item.status),
            created_at=db_item.created_at,
            processed_at=db_item.processed_at,
            error=db_item.error,
        )

