"""Database initialization, directory provisioning, and SQLite PRAGMA management."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Union

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from nova.memory.models import Base

logger = logging.getLogger("nova.memory.migrations")


def ensure_db_directory(db_path_or_url: str) -> None:
    """Ensure the parent directory for a SQLite database file exists.

    If in-memory URL (e.g. :memory:), no directory is created.
    """
    if ":memory:" in db_path_or_url or "mode=memory" in db_path_or_url:
        return

    # Strip SQLite URL prefixes if present
    path_str = db_path_or_url
    for prefix in ("sqlite+aiosqlite:///", "sqlite:///", "sqlite+aiosqlite://", "sqlite://"):
        if path_str.startswith(prefix):
            path_str = path_str[len(prefix) :]
            break

    # Strip query parameters if present (e.g. ?timeout=30)
    if "?" in path_str:
        path_str = path_str.split("?")[0]

    db_file = Path(path_str).resolve()
    parent_dir = db_file.parent

    if not parent_dir.exists():
        logger.info("Creating database directory: %s", parent_dir)
        parent_dir.mkdir(parents=True, exist_ok=True)


async def configure_sqlite_pragmas(engine: AsyncEngine) -> None:
    """Configure SQLite performance and integrity PRAGMAs.

    - PRAGMA foreign_keys = ON: Enforce relational constraints.
    - PRAGMA journal_mode = WAL: Write-Ahead Logging for high concurrency.
    - PRAGMA synchronous = NORMAL: Balance durability with disk I/O throughput.
    - PRAGMA busy_timeout = 5000: Wait up to 5s on locked database before raising error.
    """
    async with engine.begin() as conn:
        await conn.execute(text("PRAGMA foreign_keys = ON;"))
        # journal_mode cannot be set inside a transaction in some SQLite configs,
        # but execution on fresh connection works
        try:
            await conn.execute(text("PRAGMA journal_mode = WAL;"))
        except Exception as e:
            logger.debug("WAL journal_mode PRAGMA skipped or failed (e.g. in-memory DB): %s", e)
        await conn.execute(text("PRAGMA synchronous = NORMAL;"))
        await conn.execute(text("PRAGMA busy_timeout = 5000;"))


async def init_db(engine: AsyncEngine) -> None:
    """Initialize database schema idempotently.

    Creates all tables defined in Base metadata if they do not exist.
    """
    await configure_sqlite_pragmas(engine)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("SQLite authoritative database schema initialized successfully.")
