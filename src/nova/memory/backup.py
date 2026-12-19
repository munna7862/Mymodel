"""Atomic SQLite Memory Backup and Restore Manager for Project NOVA."""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import sqlite3
import tempfile
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class MemoryBackupManager:
    """Handles consistent SQLite database backups, SHA-256 verification, and atomic restoration."""

    @staticmethod
    def compute_sha256(file_path: Path) -> str:
        """Compute SHA-256 hash of a file."""
        hasher = hashlib.sha256()
        with open(file_path, "rb") as f:
            while chunk := f.read(65536):
                hasher.update(chunk)
        return hasher.hexdigest()

    @classmethod
    def create_backup(
        cls,
        db_path: Path,
        backup_dir: Path,
        prefix: str = "nova_memory",
    ) -> Path:
        """Create an atomic, consistent backup of the SQLite database with checksum."""
        db_path = Path(db_path)
        backup_dir = Path(backup_dir)
        backup_dir.mkdir(parents=True, exist_ok=True)

        if not db_path.exists():
            raise FileNotFoundError(f"Source database file not found: {db_path}")

        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        backup_path = backup_dir / f"{prefix}_{timestamp}_{uuid.uuid4().hex}.db"
        checksum_path = backup_path.with_suffix(".db.sha256")

        # A raw file copy can silently omit committed WAL transactions. Only publish
        # a completed, validated SQLite snapshot, with a distinct name for every run.
        uri = db_path.resolve().as_uri() + "?mode=ro"
        with tempfile.TemporaryDirectory(dir=backup_dir, prefix=".nova-backup-") as directory:
            staged = Path(directory) / "snapshot.db"
            with closing(sqlite3.connect(uri, uri=True)) as source:
                with closing(sqlite3.connect(staged)) as destination:
                    source.backup(destination)
            cls._check_sqlite(staged)
            checksum = cls.compute_sha256(staged)
            checksum_path.write_text(checksum, encoding="utf-8")
            try:
                os.replace(staged, backup_path)
            except OSError:
                checksum_path.unlink(missing_ok=True)
                raise

        logger.info("Backup successfully created at %s (SHA-256: %s)", backup_path, checksum)
        return backup_path

    @staticmethod
    def _check_sqlite(path: Path) -> None:
        if path.stat().st_size == 0:
            raise ValueError("Empty SQLite backup")
        uri = path.resolve().as_uri() + "?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("SQLite backup integrity check failed")

    @classmethod
    def verify_backup(cls, backup_path: Path) -> bool:
        """Verify the integrity of a backup file against its checksum."""
        backup_path = Path(backup_path)
        checksum_path = backup_path.parent / f"{backup_path.name}.sha256"

        if not backup_path.exists() or not checksum_path.exists():
            return False

        expected_checksum = checksum_path.read_text(encoding="utf-8").strip()
        actual_checksum = cls.compute_sha256(backup_path)
        return expected_checksum == actual_checksum

    @classmethod
    def restore_backup(
        cls,
        backup_path: Path,
        target_db_path: Path,
    ) -> bool:
        """Restore database from backup file after verifying checksum."""
        backup_path = Path(backup_path)
        target_db_path = Path(target_db_path)

        if not cls.verify_backup(backup_path):
            raise ValueError(
                f"Backup verification failed for {backup_path}. Checksum mismatch or file missing."
            )

        target_db_path.parent.mkdir(parents=True, exist_ok=True)

        # Restore offline. Never discard journals or unlink a live database first.
        with tempfile.NamedTemporaryFile(
            dir=target_db_path.parent, prefix=".nova-restore-", delete=False
        ) as staging:
            staged = Path(staging.name)
        try:
            shutil.copyfile(backup_path, staged)
            expected = backup_path.with_name(backup_path.name + ".sha256").read_text().strip()
            if cls.compute_sha256(staged) != expected or staged.stat().st_size == 0:
                raise ValueError("Invalid or changed SQLite backup")
            cls._check_sqlite(staged)
            if any(Path(str(target_db_path) + suffix).exists()
                   for suffix in ("-wal", "-shm", "-journal")):
                raise RuntimeError("Close SQLite connections and checkpoint the database before restoring.")
            os.replace(staged, target_db_path)
        finally:
            staged.unlink(missing_ok=True)

        logger.info("Database successfully restored to %s", target_db_path)
        return True

    @classmethod
    def list_backups(cls, backup_dir: Path) -> List[Dict[str, Any]]:
        """List all valid backups in the specified backup directory."""
        backup_dir = Path(backup_dir)
        if not backup_dir.exists():
            return []

        backups = []
        for file in backup_dir.glob("*.db"):
            is_valid = cls.verify_backup(file)
            size_bytes = file.stat().st_size
            created_at = datetime.fromtimestamp(file.stat().st_mtime, timezone.utc).isoformat()
            backups.append({
                "path": str(file),
                "filename": file.name,
                "size_bytes": size_bytes,
                "created_at": created_at,
                "verified": is_valid,
            })

        return sorted(backups, key=lambda x: x["created_at"], reverse=True)
