"""Sandboxed Filesystem Tools for Nova.

Enforces workspace boundary containment, canonical path resolution, traversal protection,
symlink/junction escape defense, and strict file size limits.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field

from nova.tools.policy import (
    SecurityBoundaryError,
    ToolCapability,
    ToolSecurityError,
)
from nova.tools.registry import BaseTool

logger = logging.getLogger("nova.tools.filesystem")


class PathResolver:
    """Safely resolves and validates filesystem paths within a designated workspace root."""

    def __init__(self, workspace_root: Union[str, Path]):
        self.workspace_root = Path(workspace_root).resolve()

    def resolve_safe_path(self, user_path: Union[str, Path], must_exist: bool = False) -> Path:
        """Resolve path canonical form and verify it resides strictly inside workspace_root.
        
        Protects against:
        - Absolute paths outside workspace
        - Relative '..' directory traversal
        - Symlink and junction target escaping
        """
        raw_path = Path(user_path)
        
        # If relative, anchor to workspace root
        if not raw_path.is_absolute():
            target_path = (self.workspace_root / raw_path).resolve()
        else:
            target_path = raw_path.resolve()

        # Workspace containment check
        try:
            # target_path must be relative to workspace_root
            target_path.relative_to(self.workspace_root)
        except ValueError:
            raise SecurityBoundaryError(
                f"Path '{user_path}' escapes workspace boundary '{self.workspace_root}'"
            )

        # Check realpath in case of symlinks / junctions
        real_target = Path(os.path.realpath(str(target_path)))
        real_root = Path(os.path.realpath(str(self.workspace_root)))
        try:
            real_target.relative_to(real_root)
        except ValueError:
            raise SecurityBoundaryError(
                f"Resolved symlink target '{real_target}' escapes workspace root '{real_root}'"
            )

        if must_exist and not target_path.exists():
            raise FileNotFoundError(f"File or directory not found: '{user_path}'")

        return target_path


class ReadFileInput(BaseModel):
    path: str = Field(..., description="Relative or absolute path inside workspace to read")
    max_bytes: int = Field(10 * 1024 * 1024, description="Maximum bytes to read (default 10MB)")
    offset: int = Field(0, description="Byte offset to start reading from")


class ReadFileTool(BaseTool):
    """Safely reads file contents from within the workspace."""

    name = "workspace_read_file"
    description = "Read text content from a file inside the sandboxed workspace."
    required_capabilities = [ToolCapability.WORKSPACE_READ.value]
    parameters_model = ReadFileInput

    def __init__(self, workspace_root: Union[str, Path] = "."):
        self.resolver = PathResolver(workspace_root)

    def run(self, path: str, max_bytes: int = 10 * 1024 * 1024, offset: int = 0) -> str:
        safe_path = self.resolver.resolve_safe_path(path, must_exist=True)
        
        if safe_path.is_dir():
            raise IsADirectoryError(f"Target path '{path}' is a directory, not a file.")

        file_size = safe_path.stat().st_size
        if file_size > max_bytes and offset == 0:
            raise ToolSecurityError(
                f"File size ({file_size} bytes) exceeds configured max limit ({max_bytes} bytes)."
            )

        with open(safe_path, "r", encoding="utf-8", errors="replace") as f:
            if offset > 0:
                f.seek(offset)
            return f.read(max_bytes)


class WriteFileInput(BaseModel):
    path: str = Field(..., description="Path inside workspace to write to")
    content: str = Field(..., description="Text content to write into file")
    overwrite: bool = Field(True, description="Whether to overwrite if file already exists")
    max_bytes: int = Field(10 * 1024 * 1024, description="Maximum allowed content size")


class WriteFileTool(BaseTool):
    """Safely writes file contents within the sandboxed workspace."""

    name = "workspace_write_file"
    description = "Write text content to a file inside the sandboxed workspace."
    required_capabilities = [ToolCapability.WORKSPACE_WRITE.value]
    parameters_model = WriteFileInput

    def __init__(self, workspace_root: Union[str, Path] = "."):
        self.resolver = PathResolver(workspace_root)

    def run(self, path: str, content: str, overwrite: bool = True, max_bytes: int = 10 * 1024 * 1024) -> Dict[str, Any]:
        encoded = content.encode("utf-8")
        if len(encoded) > max_bytes:
            raise ToolSecurityError(
                f"Content payload size ({len(encoded)} bytes) exceeds max limit ({max_bytes} bytes)."
            )

        safe_path = self.resolver.resolve_safe_path(path, must_exist=False)

        if safe_path.exists() and not overwrite:
            raise FileExistsError(f"File '{path}' already exists and overwrite is False.")

        safe_path.parent.mkdir(parents=True, exist_ok=True)
        with open(safe_path, "w", encoding="utf-8") as f:
            f.write(content)

        return {
            "path": str(safe_path.relative_to(self.resolver.workspace_root)),
            "bytes_written": len(encoded),
            "status": "written",
        }


class ListDirectoryInput(BaseModel):
    path: str = Field(".", description="Path to directory inside workspace")
    recursive: bool = Field(False, description="Whether to list recursively")
    max_entries: int = Field(500, description="Max entries to return")


class ListDirectoryTool(BaseTool):
    """Safely lists files and folders inside the workspace directory."""

    name = "workspace_list_dir"
    description = "List files and directories within the sandboxed workspace."
    required_capabilities = [ToolCapability.WORKSPACE_READ.value]
    parameters_model = ListDirectoryInput

    def __init__(self, workspace_root: Union[str, Path] = "."):
        self.resolver = PathResolver(workspace_root)

    def run(self, path: str = ".", recursive: bool = False, max_entries: int = 500) -> List[Dict[str, Any]]:
        safe_path = self.resolver.resolve_safe_path(path, must_exist=True)

        if not safe_path.is_dir():
            raise NotADirectoryError(f"Target path '{path}' is not a directory.")

        results: List[Dict[str, Any]] = []
        if recursive:
            iterator = safe_path.rglob("*")
        else:
            iterator = safe_path.iterdir()

        for item in iterator:
            if len(results) >= max_entries:
                break
            try:
                rel = item.relative_to(self.resolver.workspace_root)
                results.append({
                    "name": item.name,
                    "path": str(rel),
                    "is_dir": item.is_dir(),
                    "size_bytes": item.stat().st_size if item.is_file() else None,
                })
            except Exception:
                continue

        return results
