"""Workspace snapshot manager, rollback guard, and security audit logger."""

from __future__ import annotations

import hashlib
import json
import logging
import os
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
    roots: tuple[Path, ...]
    exclusions: frozenset[str]
    files: Dict[str, FileState] = field(default_factory=dict)


class WorkspaceSnapshotManager:
    """Captures pre-execution baselines, tracks mutations, and reports incomplete rollbacks."""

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
        self.ignored_dirs = self.DEFAULT_IGNORED_DIRS if ignored_dirs is None else ignored_dirs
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

    def _scan(self, snapshot: WorkspaceSnapshot, *, keep_content: bool = False) -> Dict[str, FileState]:
        """Use exactly the same scope for both passes. Never infer absence after a read error."""
        files: Dict[str, FileState] = {}
        audit_path = self.audit_log_path.resolve()

        def fail(error: OSError) -> None:
            raise error

        def excluded(path: Path) -> bool:
            rel = path.relative_to(self.workspace_root)
            return any(part in snapshot.exclusions for part in rel.parts) or any(
                parent.as_posix() in snapshot.exclusions for parent in (rel, *rel.parents)
            )

        for root in snapshot.roots:
            self._validate_path(root)
            if excluded(root):
                continue
            try:
                root.stat()
            except FileNotFoundError:
                continue
            if not root.is_dir() or root.resolve() != root:
                raise SecurityViolationError(f"Invalid snapshot directory: {root}")
            for base, dirs, names in os.walk(root, onerror=fail):
                directory = Path(base)
                dirs[:] = [name for name in dirs if not excluded(directory / name)]
                for name in dirs + names:
                    path = directory / name
                    if path.is_symlink() or self._validate_path(path) != path:
                        raise SecurityViolationError(f"Cannot snapshot redirected path: {path}")
                for name in names:
                    path = directory / name
                    if path == audit_path:
                        continue
                    rel = path.relative_to(self.workspace_root).as_posix()
                    content = path.read_bytes()
                    files[rel] = FileState(
                        rel, hashlib.sha256(content).hexdigest(), len(content),
                        content if keep_content else b"",
                    )
        return files

    def capture_snapshot(
        self,
        snapshot_id: Optional[str] = None,
        subdirectories: Optional[List[str]] = None,
    ) -> str:
        """Require a complete, readable baseline before allowing tool execution."""
        snap_id = snapshot_id or f"snap_{uuid.uuid4().hex[:10]}"
        roots = tuple(self._validate_path(self.workspace_root / sub) for sub in
                      (["."] if subdirectories is None else subdirectories))
        snapshot = WorkspaceSnapshot(
            snapshot_id=snap_id,
            timestamp=time.time(),
            workspace_root=str(self.workspace_root),
            roots=roots,
            exclusions=frozenset(self.ignored_dirs),
        )
        snapshot.files = self._scan(snapshot, keep_content=True)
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

        current = self._scan(snapshot)
        original = snapshot.files
        return {
            "created": sorted(current.keys() - original.keys()),
            "modified": sorted(
                rel for rel in current.keys() & original.keys()
                if current[rel].sha256 != original[rel].sha256
            ),
            "deleted": sorted(original.keys() - current.keys()),
        }

    def rollback(self, snapshot_id: str) -> Dict[str, Any]:
        """Perform best-effort rollback of all file changes back to the specified snapshot baseline."""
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

        failed = (
            set(diffs["created"]) - set(removed_created)
            | set(diffs["modified"]) - set(reverted_modified)
            | set(diffs["deleted"]) - set(restored_deleted)
        )
        return {
            "snapshot_id": snapshot_id,
            "status": "partial" if failed else "rolled_back",
            "failed": sorted(failed),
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
            self.audit_log_path.parent.mkdir(parents=True, exist_ok=True)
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
