"""Atomic workspace snapshot manager, rollback guard, and security audit logger."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

logger = logging.getLogger("nova.agent.snapshot_manager")


class SecurityViolationError(Exception):
    """Raised when an operation attempts to access or mutate forbidden paths outside workspace."""
    pass


@dataclass
class FileState:
    """Captured state of a single file in the workspace."""

    relative_path: str
    sha256: str
    size_bytes: int
    content_bytes: bytes


@dataclass
class WorkspaceSnapshot:
    """Full snapshot of monitored workspace files at a point in time."""

    snapshot_id: str
    timestamp: float
    workspace_root: str
    files: Dict[str, FileState] = field(default_factory=dict)


class WorkspaceSnapshotManager:
    """Captures pre-execution baselines, tracks mutations, and executes atomic rollbacks."""

    DEFAULT_IGNORED_DIRS = {
        ".git",
        "__pycache__",
        ".pytest_cache",
        ".venv",
        "venv",
        "node_modules",
        "data/security",
        ".idea",
        ".vscode",
        ".agents",
        ".gemini",
    }

    def __init__(
        self,
        workspace_root: Optional[Path | str] = None,
        audit_log_path: Optional[Path | str] = None,
        ignored_dirs: Optional[Set[str]] = None,
    ) -> None:
        self.workspace_root = Path(workspace_root or Path.cwd()).resolve()
        self.audit_log_path = Path(
            audit_log_path or (self.workspace_root / "data" / "security" / "tool_audit.log")
        )
        self.ignored_dirs = ignored_dirs or self.DEFAULT_IGNORED_DIRS
        self._snapshots: Dict[str, WorkspaceSnapshot] = {}

    def _validate_path(self, target_path: Path) -> Path:
        """Ensure path is within the workspace boundary."""
        resolved = target_path.resolve()
        try:
            resolved.relative_to(self.workspace_root)
        except ValueError:
            raise SecurityViolationError(
                f"Path traversal blocked: '{target_path}' is outside workspace root '{self.workspace_root}'."
            )
        return resolved

    def capture_snapshot(
        self,
        snapshot_id: Optional[str] = None,
        subdirectories: Optional[List[str]] = None,
    ) -> str:
        """Capture SHA-256 hashes and contents of all files in the monitored workspace."""
        snap_id = snapshot_id or f"snap_{uuid.uuid4().hex[:10]}"
        snapshot = WorkspaceSnapshot(
            snapshot_id=snap_id,
            timestamp=time.time(),
            workspace_root=str(self.workspace_root),
        )

        scan_roots = (
            [self.workspace_root / sub for sub in subdirectories]
            if subdirectories
            else [self.workspace_root]
        )

        for scan_root in scan_roots:
            if not scan_root.exists():
                continue

            self._validate_path(scan_root)

            for root, dirs, files in os.walk(scan_root):
                # Filter out ignored directories
                dirs[:] = [
                    d
                    for d in dirs
                    if d not in self.ignored_dirs
                    and not any(
                        (Path(root) / d)
                        .resolve()
                        .relative_to(self.workspace_root)
                        .as_posix()
                        .startswith(ign)
                        for ign in self.ignored_dirs
                    )
                ]

                for file_name in files:
                    file_path = Path(root) / file_name
                    try:
                        rel_path = file_path.relative_to(self.workspace_root).as_posix()
                        # Avoid tracking the audit log itself
                        if "tool_audit.log" in rel_path:
                            continue

                        content = file_path.read_bytes()
                        sha = hashlib.sha256(content).hexdigest()
                        snapshot.files[rel_path] = FileState(
                            relative_path=rel_path,
                            sha256=sha,
                            size_bytes=len(content),
                            content_bytes=content,
                        )
                    except Exception as e:
                        logger.debug("Skipping unreadable file during snapshot: %s (%s)", file_path, e)

        self._snapshots[snap_id] = snapshot
        logger.info(
            "Captured workspace snapshot '%s' with %d tracked files.",
            snap_id,
            len(snapshot.files),
        )
        return snap_id

    def get_diffs(self, snapshot_id: str) -> Dict[str, List[str]]:
        """Calculate created, modified, and deleted files since the snapshot baseline."""
        snapshot = self._snapshots.get(snapshot_id)
        if not snapshot:
            raise KeyError(f"Snapshot ID '{snapshot_id}' not found.")

        created: List[str] = []
        modified: List[str] = []
        deleted: List[str] = []

        current_files: Set[str] = set()

        for root, dirs, files in os.walk(self.workspace_root):
            dirs[:] = [d for d in dirs if d not in self.ignored_dirs]
            for file_name in files:
                file_path = Path(root) / file_name
                try:
                    rel_path = file_path.relative_to(self.workspace_root).as_posix()
                    if "tool_audit.log" in rel_path:
                        continue
                    current_files.add(rel_path)

                    if rel_path not in snapshot.files:
                        created.append(rel_path)
                    else:
                        current_content = file_path.read_bytes()
                        current_sha = hashlib.sha256(current_content).hexdigest()
                        if current_sha != snapshot.files[rel_path].sha256:
                            modified.append(rel_path)
                except Exception:
                    pass

        for rel_path in snapshot.files:
            if rel_path not in current_files:
                deleted.append(rel_path)

        return {
            "created": sorted(created),
            "modified": sorted(modified),
            "deleted": sorted(deleted),
        }

    def rollback(self, snapshot_id: str) -> Dict[str, Any]:
        """Perform atomic rollback of all file changes back to the specified snapshot baseline."""
        snapshot = self._snapshots.get(snapshot_id)
        if not snapshot:
            raise KeyError(f"Snapshot ID '{snapshot_id}' not found.")

        diffs = self.get_diffs(snapshot_id)
        reverted_modified: List[str] = []
        removed_created: List[str] = []
        restored_deleted: List[str] = []

        # 1. Remove created files
        for rel_path in diffs["created"]:
            target_file = self.workspace_root / rel_path
            try:
                if target_file.exists():
                    target_file.unlink()
                    removed_created.append(rel_path)
            except Exception as e:
                logger.error("Failed to remove created file %s during rollback: %s", rel_path, e)

        # 2. Revert modified files
        for rel_path in diffs["modified"]:
            target_file = self.workspace_root / rel_path
            baseline = snapshot.files.get(rel_path)
            if baseline:
                try:
                    target_file.parent.mkdir(parents=True, exist_ok=True)
                    target_file.write_bytes(baseline.content_bytes)
                    reverted_modified.append(rel_path)
                except Exception as e:
                    logger.error("Failed to revert modified file %s during rollback: %s", rel_path, e)

        # 3. Restore deleted files
        for rel_path in diffs["deleted"]:
            target_file = self.workspace_root / rel_path
            baseline = snapshot.files.get(rel_path)
            if baseline:
                try:
                    target_file.parent.mkdir(parents=True, exist_ok=True)
                    target_file.write_bytes(baseline.content_bytes)
                    restored_deleted.append(rel_path)
                except Exception as e:
                    logger.error("Failed to restore deleted file %s during rollback: %s", rel_path, e)

        logger.warning(
            "Rollback completed for snapshot '%s': removed %d created, reverted %d modified, restored %d deleted.",
            snapshot_id,
            len(removed_created),
            len(reverted_modified),
            len(restored_deleted),
        )

        return {
            "snapshot_id": snapshot_id,
            "status": "rolled_back",
            "removed_created": removed_created,
            "reverted_modified": reverted_modified,
            "restored_deleted": restored_deleted,
        }

    def log_audit_entry(
        self,
        goal: str,
        plan_id: str,
        status: str,
        diffs: Optional[Dict[str, Any]] = None,
        error: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Append an immutable structured audit log entry to tool_audit.log."""
        self.audit_log_path.parent.mkdir(parents=True, exist_ok=True)

        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "plan_id": plan_id,
            "goal": goal,
            "status": status,
            "diffs": diffs or {"created": [], "modified": [], "deleted": []},
            "error": error,
            "details": details or {},
        }

        try:
            with open(self.audit_log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
        except Exception as e:
            logger.error("Failed to write to security audit log: %s", e)

    def clear_snapshot(self, snapshot_id: str) -> bool:
        """Clear snapshot state from memory."""
        if snapshot_id in self._snapshots:
            del self._snapshots[snapshot_id]
            return True
        return False
