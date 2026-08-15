"""Sandboxed Shell Execution Tool for Nova.

Enforces explicit executable whitelists, workspace working directory confinement,
execution timeouts, output truncation, and environment secret sanitization.
"""

from __future__ import annotations

import logging
import os
import shlex
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Union

from pydantic import BaseModel, Field

from nova.tools.policy import (
    ExecutionTimeoutError,
    SecurityBoundaryError,
    ToolCapability,
    ToolSecurityError,
)
from nova.tools.registry import BaseTool

logger = logging.getLogger("nova.tools.shell")


class ShellExecutionInput(BaseModel):
    command: List[str] = Field(..., description="Command binary and arguments list (e.g. ['python', '--version'])")
    timeout_seconds: float = Field(5.0, description="Max execution time in seconds")
    working_dir: str = Field(".", description="Working directory relative to workspace root")
    max_output_chars: int = Field(8192, description="Max characters to capture for stdout/stderr")


class SandboxedShellTool(BaseTool):
    """Safely executes authorized system binaries in an isolated subprocess."""

    name = "workspace_execute_command"
    description = "Execute an allowed binary command with restricted directory and environment."
    required_capabilities = [ToolCapability.WORKSPACE_EXECUTE_PYTHON.value]
    parameters_model = ShellExecutionInput

    DEFAULT_ALLOWED_EXECUTABLES: Set[str] = {
        "python",
        "python.exe",
        "pytest",
        "pytest.exe",
        "git",
        "git.exe",
        "ruff",
        "ruff.exe",
        "uv",
        "uv.exe",
        "pip",
        "pip.exe",
    }

    SAFE_ENV_VARIABLES: Set[str] = {
        "PATH",
        "PATHEXT",
        "SYSTEMROOT",
        "WINDIR",
        "TEMP",
        "TMP",
        "LANG",
        "LC_ALL",
        "PYTHONPATH",
        "USERPROFILE",
        "HOME",
    }

    def __init__(
        self,
        workspace_root: Union[str, Path] = ".",
        allowed_executables: Optional[Set[str]] = None,
        default_timeout: float = 5.0,
    ):
        self.workspace_root = Path(workspace_root).resolve()
        self.allowed_executables = allowed_executables or set(self.DEFAULT_ALLOWED_EXECUTABLES)
        self.default_timeout = default_timeout

    def _sanitize_env(self) -> Dict[str, str]:
        """Produce a sanitized environment dictionary excluding sensitive secrets."""
        clean_env: Dict[str, str] = {}
        for key, val in os.environ.items():
            if key.upper() in self.SAFE_ENV_VARIABLES:
                clean_env[key] = val
        # Ensure workspace root is in PYTHONPATH
        existing_pythonpath = clean_env.get("PYTHONPATH", "")
        if existing_pythonpath:
            clean_env["PYTHONPATH"] = f"{self.workspace_root}{os.pathsep}{existing_pythonpath}"
        else:
            clean_env["PYTHONPATH"] = str(self.workspace_root)
        return clean_env

    def _resolve_working_dir(self, user_dir: str) -> Path:
        """Resolve working directory and verify it is inside workspace."""
        raw_dir = Path(user_dir)
        if not raw_dir.is_absolute():
            target_dir = (self.workspace_root / raw_dir).resolve()
        else:
            target_dir = raw_dir.resolve()

        try:
            target_dir.relative_to(self.workspace_root)
        except ValueError:
            raise SecurityBoundaryError(
                f"Working directory '{user_dir}' escapes workspace '{self.workspace_root}'"
            )

        if not target_dir.is_dir():
            raise NotADirectoryError(f"Working directory not found: '{user_dir}'")
        return target_dir

    def _truncate_output(self, text: str, max_chars: int) -> tuple[str, bool]:
        """Safely truncate output text if it exceeds maximum limit."""
        if len(text) > max_chars:
            truncated = text[:max_chars] + f"\n... [TRUNCATED: Output exceeded {max_chars} characters]"
            return truncated, True
        return text, False

    def run(
        self,
        command: Union[List[str], str],
        timeout_seconds: Optional[float] = None,
        working_dir: str = ".",
        max_output_chars: int = 8192,
    ) -> Dict[str, Any]:
        """Execute command in sandboxed subprocess."""
        if isinstance(command, str):
            # Parse command string into argument list
            args = shlex.split(command, posix=(os.name != "nt"))
        elif isinstance(command, list):
            args = [str(arg) for arg in command]
        else:
            raise ToolSecurityError(f"Invalid command format: {type(command)}")

        if not args:
            raise ToolSecurityError("Command argument list cannot be empty.")

        binary_name = Path(args[0]).name.lower()
        if binary_name not in self.allowed_executables and args[0].lower() not in self.allowed_executables:
            raise ToolSecurityError(
                f"Executable '{args[0]}' is not permitted. Allowed executables: {sorted(list(self.allowed_executables))}"
            )

        cwd = self._resolve_working_dir(working_dir)
        clean_env = self._sanitize_env()
        timeout = timeout_seconds if timeout_seconds is not None else self.default_timeout

        start_time = time.perf_counter()
        try:
            # shell=False is strictly enforced to prevent shell injection / chaining
            proc = subprocess.run(
                args,
                cwd=str(cwd),
                env=clean_env,
                capture_output=True,
                text=True,
                timeout=timeout,
                shell=False,
            )
            duration_ms = (time.perf_counter() - start_time) * 1000.0

            stdout, stdout_trunc = self._truncate_output(proc.stdout, max_output_chars)
            stderr, stderr_trunc = self._truncate_output(proc.stderr, max_output_chars)

            return {
                "exit_code": proc.returncode,
                "stdout": stdout,
                "stderr": stderr,
                "duration_ms": duration_ms,
                "truncated": stdout_trunc or stderr_trunc,
                "working_dir": str(cwd.relative_to(self.workspace_root)),
            }

        except subprocess.TimeoutExpired as te:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            raise ExecutionTimeoutError(
                f"Command '{args[0]}' timed out after {timeout}s (elapsed: {duration_ms:.1f}ms)."
            )
        except FileNotFoundError:
            raise FileNotFoundError(f"Binary executable not found on PATH: '{args[0]}'")
