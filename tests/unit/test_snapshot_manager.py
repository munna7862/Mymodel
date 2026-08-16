"""Unit tests for WorkspaceSnapshotManager and Rollback Guards (Suite 26.3)."""

from pathlib import Path
import pytest
from nova.agent.snapshot_manager import (
    SecurityViolationError,
    WorkspaceSnapshotManager,
)


def test_snapshot_capture_and_diffs(tmp_path: Path) -> None:
    # Arrange
    workspace_dir = tmp_path / "workspace"
    workspace_dir.mkdir()
    file1 = workspace_dir / "existing.txt"
    file1.write_text("Hello Initial", encoding="utf-8")

    mgr = WorkspaceSnapshotManager(workspace_root=workspace_dir)

    # Act
    snap_id = mgr.capture_snapshot()

    # Mutate files: modify existing, create new, delete file
    file1.write_text("Hello Modified", encoding="utf-8")
    new_file = workspace_dir / "created.txt"
    new_file.write_text("New Content", encoding="utf-8")

    diffs = mgr.get_diffs(snap_id)

    # Assert
    assert diffs["modified"] == ["existing.txt"]
    assert diffs["created"] == ["created.txt"]
    assert diffs["deleted"] == []


def test_snapshot_atomic_rollback(tmp_path: Path) -> None:
    # Arrange
    workspace_dir = tmp_path / "workspace"
    workspace_dir.mkdir()
    file_mod = workspace_dir / "target.txt"
    file_mod.write_text("Original Clean State", encoding="utf-8")

    file_del = workspace_dir / "will_delete.txt"
    file_del.write_text("Preserved File", encoding="utf-8")

    mgr = WorkspaceSnapshotManager(workspace_root=workspace_dir)
    snap_id = mgr.capture_snapshot()

    # Execute mutations
    file_mod.write_text("Corrupted Malformed State", encoding="utf-8")
    file_del.unlink()
    file_new = workspace_dir / "unwanted_created.txt"
    file_new.write_text("Dirty Artifact", encoding="utf-8")

    # Act
    rollback_report = mgr.rollback(snap_id)

    # Assert
    assert rollback_report["status"] == "rolled_back"
    assert file_mod.read_text(encoding="utf-8") == "Original Clean State"
    assert not file_new.exists()
    assert file_del.exists()
    assert file_del.read_text(encoding="utf-8") == "Preserved File"


def test_snapshot_security_path_traversal(tmp_path: Path) -> None:
    # Arrange
    workspace_dir = tmp_path / "workspace"
    workspace_dir.mkdir()
    outside_dir = tmp_path / "system"
    outside_dir.mkdir()

    mgr = WorkspaceSnapshotManager(workspace_root=workspace_dir)

    # Act & Assert
    with pytest.raises(SecurityViolationError) as exc_info:
        mgr._validate_path(outside_dir)
    assert "Path traversal blocked" in str(exc_info.value)


def test_snapshot_audit_logging(tmp_path: Path) -> None:
    # Arrange
    workspace_dir = tmp_path / "workspace"
    workspace_dir.mkdir()
    audit_file = workspace_dir / "data" / "security" / "tool_audit.log"

    mgr = WorkspaceSnapshotManager(
        workspace_root=workspace_dir,
        audit_log_path=audit_file,
    )

    # Act
    mgr.log_audit_entry(
        goal="Test plan audit logging",
        plan_id="plan_audit_123",
        status="completed",
        diffs={"created": ["out.txt"], "modified": [], "deleted": []},
        details={"steps": 3},
    )

    # Assert
    assert audit_file.exists()
    content = audit_file.read_text(encoding="utf-8")
    assert "plan_audit_123" in content
    assert "Test plan audit logging" in content
