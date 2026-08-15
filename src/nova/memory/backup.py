"""Atomic SQLite Memory Backup and Restore Manager for Project NOVA."""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import sqlite3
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
        backup_filename = f"{prefix}_{timestamp}.db"
        backup_path = backup_dir / backup_filename
        checksum_path = backup_dir / f"{backup_filename}.sha256"

        # Use SQLite backup API for online atomic copy
        try:
            source_conn = sqlite3.connect(str(db_path))
            dest_conn = sqlite3.connect(str(backup_path))
            with dest_conn:
                source_conn.backup(dest_conn)
            dest_conn.close()
            source_conn.close()
        except Exception as e:
            # Fallback to copy if backup API fails
            logger.warning("SQLite backup API error, falling back to copy: %s", e)
            shutil.copy2(db_path, backup_path)

        # Compute and persist SHA256 checksum
        checksum = cls.compute_sha256(backup_path)
        checksum_path.write_text(checksum, encoding="utf-8")

        logger.info("Backup successfully created at %s (SHA-256: %s)", backup_path, checksum)
        return backup_path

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

        # Atomic replace
        temp_target = target_db_path.with_suffix(".restore_tmp")
        shutil.copy2(backup_path, temp_target)
        if target_db_path.exists():
            target_db_path.unlink()
        temp_target.rename(target_db_path)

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
