"""Authoritative asynchronous SQLite store for persistent memory management."""

from __future__ import annotations

import json
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncGenerator, Dict, List, Optional, Sequence, Union

from sqlalchemy import desc, func, select, update as sa_update
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from nova.memory.migrations import ensure_db_directory, init_db
from nova.memory.models import (
    MemoryDBModel,
    MemoryItem,
    MemoryItemCreate,
    MemoryItemUpdate,
    MemoryStatus,
    MemoryType,
)

logger = logging.getLogger("nova.memory.sqlite_store")


class SQLiteMemoryStore:
    """Production-grade asynchronous SQLite store for authoritative memory persistence."""

    def __init__(
        self,
        db_url: str = "sqlite+aiosqlite:///data/nova.db",
        echo: bool = False,
    ) -> None:
        """Initialize SQLite Memory Store configuration.

        Args:
            db_url: Async SQLite database URL (e.g. 'sqlite+aiosqlite:///data/nova.db'
                    or 'sqlite+aiosqlite:///:memory:').
            echo: Whether to echo SQL statements to stdout/logger.
        """
        self._raw_url = db_url
        self._echo = echo
        self._engine: Optional[AsyncEngine] = None
        self._session_factory: Optional[async_sessionmaker[AsyncSession]] = None
        self._initialized = False

    @property
    def engine(self) -> AsyncEngine:
        """Return the underlying AsyncEngine instance."""
        if not self._engine:
            raise RuntimeError("SQLiteMemoryStore has not been initialized. Call await store.initialize() first.")
        return self._engine

    @property
    def session_factory(self) -> async_sessionmaker[AsyncSession]:
        """Return the configured async_sessionmaker."""
        if not self._session_factory:
            raise RuntimeError("SQLiteMemoryStore has not been initialized. Call await store.initialize() first.")
        return self._session_factory

    async def initialize(self) -> None:
        """Ensure parent directories exist, create engine, and initialize tables idempotently."""
        if self._initialized and self._engine:
            return

        ensure_db_directory(self._raw_url)

        self._engine = create_async_engine(
            self._raw_url,
            echo=self._echo,
            future=True,
        )

        self._session_factory = async_sessionmaker(
            bind=self._engine,
            expire_on_commit=False,
            autoflush=False,
        )

        await init_db(self._engine)
        self._initialized = True
        logger.info("SQLiteMemoryStore successfully connected and initialized on %s", self._raw_url)

    async def close(self) -> None:
        """Gracefully dispose of connection pools and active engine resources."""
        if self._engine:
            await self._engine.dispose()
            self._engine = None
            self._session_factory = None
            self._initialized = False
            logger.info("SQLiteMemoryStore connection pool closed.")

    @asynccontextmanager
    async def transaction(self) -> AsyncGenerator[AsyncSession, None]:
        """Provide an isolated, atomic transactional async session.

        Automatically commits on successful exit, or rolls back if an unhandled exception occurs.
        """
        if not self._session_factory:
            await self.initialize()

        assert self._session_factory is not None
        session: AsyncSession = self._session_factory()
        try:
            async with session.begin():
                yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()

    async def create(self, item: Union[MemoryItem, MemoryItemCreate]) -> MemoryItem:
        """Persist a new authoritative memory record into SQLite.

        Args:
            item: Either a validated MemoryItem or a MemoryItemCreate request payload.

        Returns:
            The stored MemoryItem with populated ID and timestamps.
        """
        if isinstance(item, MemoryItemCreate):
            domain_item = MemoryItem(
                type=item.type,
                content=item.content,
                importance=item.importance,
                confidence=item.confidence,
                provenance=item.provenance,
                source_type=item.source_type,
                source_id=item.source_id,
                status=item.status,
                is_simulation=item.is_simulation,
            )
        else:
            domain_item = item

        db_model = domain_item.to_orm_model()

        async with self.transaction() as session:
            session.add(db_model)
            await session.flush()
            return MemoryItem.from_orm_model(db_model)

    async def create_many(
        self,
        items: Sequence[Union[MemoryItem, MemoryItemCreate]],
    ) -> List[MemoryItem]:
        """Atomically persist a batch of memory records in a single transaction.

        If any item fails or an exception occurs, the entire batch is rolled back.
        """
        if not items:
            return []

        domain_items: List[MemoryItem] = []
        for it in items:
            if isinstance(it, MemoryItemCreate):
                domain_items.append(
                    MemoryItem(
                        type=it.type,
                        content=it.content,
                        importance=it.importance,
                        confidence=it.confidence,
                        provenance=it.provenance,
                        source_type=it.source_type,
                        source_id=it.source_id,
                        status=it.status,
                        is_simulation=it.is_simulation,
                    )
                )
            else:
                domain_items.append(it)

        db_models = [d.to_orm_model() for d in domain_items]

        async with self.transaction() as session:
            for m in db_models:
                session.add(m)
            await session.flush()
            return [MemoryItem.from_orm_model(m) for m in db_models]

    async def get(self, memory_id: str) -> Optional[MemoryItem]:
        """Fetch a single memory item by its unique ID."""
        async with self.transaction() as session:
            result = await session.execute(
                select(MemoryDBModel).where(MemoryDBModel.id == memory_id)
            )
            db_item = result.scalar_one_or_none()
            if db_item is None:
                return None
            return MemoryItem.from_orm_model(db_item)

    async def get_many(self, memory_ids: Sequence[str]) -> List[MemoryItem]:
        """Fetch multiple memory items by their IDs in a single query."""
        if not memory_ids:
            return []
        async with self.transaction() as session:
            result = await session.execute(
                select(MemoryDBModel).where(MemoryDBModel.id.in_(memory_ids))
            )
            db_items = result.scalars().all()
            return [MemoryItem.from_orm_model(m) for m in db_items]

    async def update(
        self,
        memory_id: str,
        update_data: Union[MemoryItemUpdate, Dict[str, Any]],
    ) -> Optional[MemoryItem]:
        """Update an existing memory record's fields safely.

        Args:
            memory_id: UUID of target memory.
            update_data: MemoryItemUpdate model or dict of changed attributes.

        Returns:
            The updated MemoryItem, or None if record does not exist.
        """
        async with self.transaction() as session:
            result = await session.execute(
                select(MemoryDBModel).where(MemoryDBModel.id == memory_id).with_for_update()
            )
            db_item = result.scalar_one_or_none()
            if db_item is None:
                return None

            values_to_update = (
                update_data.model_dump(exclude_unset=True)
                if isinstance(update_data, MemoryItemUpdate)
                else update_data.copy()
            )

            for key, val in values_to_update.items():
                if val is None and key not in ("source_type", "source_id"):
                    continue
                if key == "content" and val is not None:
                    db_item.content = val
                elif key == "type" and val is not None:
                    db_item.type = val
                elif key == "importance" and val is not None:
                    db_item.importance = val
                elif key == "confidence" and val is not None:
                    db_item.confidence = val
                elif key == "provenance" and val is not None:
                    current_prov = db_item.provenance
                    if isinstance(val, dict):
                        current_prov.update(val)
                        db_item.provenance = current_prov
                    else:
                        db_item.provenance = val
                elif key == "source_type":
                    db_item.source_type = val
                elif key == "source_id":
                    db_item.source_id = val
                elif key == "status" and val is not None:
                    db_item.status = val.value if isinstance(val, MemoryStatus) else str(val)
                elif key == "is_simulation" and val is not None:
                    db_item.is_simulation = val

            db_item.updated_at = datetime.now(timezone.utc)
            await session.flush()
            return MemoryItem.from_orm_model(db_item)

    async def delete(self, memory_id: str, hard_delete: bool = False) -> bool:
        """Delete a memory record.

        By default, performs a non-destructive soft delete by updating the state to ARCHIVED.
        If hard_delete=True, removes the record row from the SQLite database.
        """
        async with self.transaction() as session:
            result = await session.execute(
                select(MemoryDBModel).where(MemoryDBModel.id == memory_id)
            )
            db_item = result.scalar_one_or_none()
            if db_item is None:
                return False

            if hard_delete:
                await session.delete(db_item)
            else:
                db_item.status = MemoryStatus.ARCHIVED.value
                db_item.updated_at = datetime.now(timezone.utc)

            await session.flush()
            return True

    async def query(
        self,
        status: Optional[Union[MemoryStatus, str]] = MemoryStatus.ACTIVE,
        type: Optional[str] = None,
        source_type: Optional[str] = None,
        source_id: Optional[str] = None,
        is_simulation: Optional[bool] = None,
        min_importance: Optional[float] = None,
        min_confidence: Optional[float] = None,
        search_query: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
        order_by: str = "created_at",
        order_desc: bool = True,
    ) -> List[MemoryItem]:
        """Query memory records with composable criteria and ordering.

        Args:
            status: Filter by lifecycle state. Set to None to query across all states.
            type: Filter by memory category/type.
            source_type: Filter by source type.
            source_id: Filter by source ID.
            is_simulation: Filter by simulation flag.
            min_importance: Minimum importance threshold (inclusive).
            min_confidence: Minimum confidence threshold (inclusive).
            search_query: Optional case-insensitive text match in content.
            limit: Maximum records to return.
            offset: Offset for pagination.
            order_by: Column to sort by ('created_at', 'updated_at', 'importance', 'confidence').
            order_desc: Whether sort order is descending.
        """
        async with self.transaction() as session:
            stmt = select(MemoryDBModel)

            if status is not None:
                status_str = status.value if isinstance(status, MemoryStatus) else str(status)
                stmt = stmt.where(MemoryDBModel.status == status_str)

            if type is not None:
                stmt = stmt.where(MemoryDBModel.type == type)

            if source_type is not None:
                stmt = stmt.where(MemoryDBModel.source_type == source_type)

            if source_id is not None:
                stmt = stmt.where(MemoryDBModel.source_id == source_id)

            if is_simulation is not None:
                stmt = stmt.where(MemoryDBModel.is_simulation == is_simulation)

            if min_importance is not None:
                stmt = stmt.where(MemoryDBModel.importance >= min_importance)

            if min_confidence is not None:
                stmt = stmt.where(MemoryDBModel.confidence >= min_confidence)

            if search_query is not None and search_query.strip():
                escaped = search_query.strip()
                stmt = stmt.where(MemoryDBModel.content.ilike(f"%{escaped}%"))

            # Order by mapping
            col_map = {
                "created_at": MemoryDBModel.created_at,
                "updated_at": MemoryDBModel.updated_at,
                "importance": MemoryDBModel.importance,
                "confidence": MemoryDBModel.confidence,
                "version": MemoryDBModel.version,
            }
            order_col = col_map.get(order_by, MemoryDBModel.created_at)
            stmt = stmt.order_by(desc(order_col) if order_desc else order_col)
            stmt = stmt.limit(limit).offset(offset)

            result = await session.execute(stmt)
            db_items = result.scalars().all()
            return [MemoryItem.from_orm_model(m) for m in db_items]

    async def count(
        self,
        status: Optional[Union[MemoryStatus, str]] = None,
        type: Optional[str] = None,
        is_simulation: Optional[bool] = None,
    ) -> int:
        """Count total matching memory records."""
        async with self.transaction() as session:
            stmt = select(func.count(MemoryDBModel.id))

            if status is not None:
                status_str = status.value if isinstance(status, MemoryStatus) else str(status)
                stmt = stmt.where(MemoryDBModel.status == status_str)

            if type is not None:
                stmt = stmt.where(MemoryDBModel.type == type)

            if is_simulation is not None:
                stmt = stmt.where(MemoryDBModel.is_simulation == is_simulation)

            result = await session.execute(stmt)
            return int(result.scalar_one())

    async def supersede_memory(
        self,
        old_id: str,
        new_content: str,
        new_type: Optional[str] = None,
        importance: Optional[float] = None,
        confidence: Optional[float] = None,
        provenance_notes: Optional[Dict[str, Any]] = None,
        source_type: Optional[str] = None,
        source_id: Optional[str] = None,
        is_simulation: Optional[bool] = None,
    ) -> MemoryItem:
        """Atomically supersede an existing memory with an updated revision.

        - Validates that the original memory exists.
        - Transitions old memory status to SUPERSEDED.
        - Generates new memory item with version = old.version + 1, supersedes_id = old_id.
        - Preserves audit trail in provenance metadata.
        """
        async with self.transaction() as session:
            result = await session.execute(
                select(MemoryDBModel).where(MemoryDBModel.id == old_id).with_for_update()
            )
            old_db = result.scalar_one_or_none()
            if old_db is None:
                raise KeyError(f"Cannot supersede non-existent memory record '{old_id}'.")

            # Update old record state to SUPERSEDED
            old_db.status = MemoryStatus.SUPERSEDED.value
            old_db.updated_at = datetime.now(timezone.utc)

            # Build provenance for new version
            new_prov = old_db.provenance.copy()
            if provenance_notes:
                new_prov.update(provenance_notes)
            new_prov["supersedes_info"] = {
                "prior_id": old_id,
                "prior_version": old_db.version,
                "superseded_at": datetime.now(timezone.utc).isoformat(),
            }

            # Create new revision
            new_item = MemoryItem(
                type=new_type or old_db.type,
                content=new_content,
                importance=importance if importance is not None else old_db.importance,
                confidence=confidence if confidence is not None else old_db.confidence,
                provenance=new_prov,
                source_type=source_type or old_db.source_type,
                source_id=source_id or old_db.source_id,
                status=MemoryStatus.ACTIVE,
                version=old_db.version + 1,
                supersedes_id=old_id,
                is_simulation=is_simulation if is_simulation is not None else old_db.is_simulation,
            )

            new_db = new_item.to_orm_model()
            session.add(new_db)
            await session.flush()
            return MemoryItem.from_orm_model(new_db)

    async def mark_contradicted(
        self,
        memory_id: str,
        reason: str,
        contradicted_by_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> MemoryItem:
        """Non-destructively mark a memory record as CONTRADICTED.

        Appends contradiction reason and source ID to the provenance audit trail.
        """
        async with self.transaction() as session:
            result = await session.execute(
                select(MemoryDBModel).where(MemoryDBModel.id == memory_id).with_for_update()
            )
            db_item = result.scalar_one_or_none()
            if db_item is None:
                raise KeyError(f"Cannot mark non-existent memory record '{memory_id}' as contradicted.")

            db_item.status = MemoryStatus.CONTRADICTED.value
            db_item.updated_at = datetime.now(timezone.utc)

            prov = db_item.provenance
            contradiction_entry = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "reason": reason,
                "contradicted_by_id": contradicted_by_id,
                "details": details or {},
            }
            if "contradictions" not in prov:
                prov["contradictions"] = []
            prov["contradictions"].append(contradiction_entry)
            db_item.provenance = prov

            await session.flush()
            return MemoryItem.from_orm_model(db_item)

    async def get_supersession_chain(self, memory_id: str) -> List[MemoryItem]:
        """Trace backward through the chain of predecessors via supersedes_id."""
        chain: List[MemoryItem] = []
        current_id: Optional[str] = memory_id

        async with self.transaction() as session:
            while current_id:
                result = await session.execute(
                    select(MemoryDBModel).where(MemoryDBModel.id == current_id)
                )
                item = result.scalar_one_or_none()
                if item is None:
                    break
                chain.append(MemoryItem.from_orm_model(item))
                current_id = item.supersedes_id

        return chain
