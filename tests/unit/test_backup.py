"""Unit tests for SQLite MemoryBackupManager."""

import sqlite3
import pytest
from pathlib import Path

from nova.memory.backup import MemoryBackupManager


def test_backup_create_verify_and_restore(tmp_path: Path) -> None:
    # 1. Seed a sample database
    db_path = tmp_path / "source_memory.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE test_data (id INTEGER PRIMARY KEY, content TEXT);")
    conn.execute("INSERT INTO test_data (content) VALUES ('Original memory item 1');")
    conn.execute("INSERT INTO test_data (content) VALUES ('Original memory item 2');")
    conn.commit()
    conn.close()

    backup_dir = tmp_path / "backups"

    # 2. Create backup
    backup_path = MemoryBackupManager.create_backup(db_path, backup_dir)
    assert backup_path.exists()
    assert (backup_dir / f"{backup_path.name}.sha256").exists()

    # 3. Verify backup
    assert MemoryBackupManager.verify_backup(backup_path) is True

    # 4. List backups
    backups = MemoryBackupManager.list_backups(backup_dir)
    assert len(backups) == 1
    assert backups[0]["verified"] is True
    assert backups[0]["filename"] == backup_path.name

    # 5. Mutate/corrupt original database
    conn = sqlite3.connect(str(db_path))
    conn.execute("DELETE FROM test_data;")
    conn.commit()
    conn.close()

    # Verify original is empty
    conn = sqlite3.connect(str(db_path))
    cur = conn.execute("SELECT COUNT(*) FROM test_data;")
    assert cur.fetchone()[0] == 0
    conn.close()

    # 6. Restore from backup
    restored = MemoryBackupManager.restore_backup(backup_path, db_path)
    assert restored is True

    # 7. Check restored data
    conn = sqlite3.connect(str(db_path))
    cur = conn.execute("SELECT COUNT(*) FROM test_data;")
    assert cur.fetchone()[0] == 2
    conn.close()


def test_backup_fails_on_tampered_file(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE foo (x INT);")
    conn.commit()
    conn.close()

    backup_dir = tmp_path / "backups"
    backup_path = MemoryBackupManager.create_backup(db_path, backup_dir)

    # Tamper with the backup file content
    with open(backup_path, "ab") as f:
        f.write(b"corrupted_bytes")

    assert MemoryBackupManager.verify_backup(backup_path) is False

    with pytest.raises(ValueError, match="Backup verification failed"):
        MemoryBackupManager.restore_backup(backup_path, tmp_path / "restored.db")
