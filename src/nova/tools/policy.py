"""Tool Security Policy & Audit Logging Engine for Nova.

Provides zero-trust capability-based access control, default-deny security boundaries,
secondary command blocklists, and immutable audit logging.
"""

from __future__ import annotations

import enum
import json
import logging
import os
import re
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Union

logger = logging.getLogger("nova.tools.policy")


class ToolCapability(str, enum.Enum):
    """Standardized granular capability definitions for Nova tools."""

    WORKSPACE_READ = "workspace.read"
    WORKSPACE_WRITE = "workspace.write"
    WORKSPACE_EXECUTE_PYTHON = "workspace.execute_python"
    WORKSPACE_EXECUTE_TESTS = "workspace.execute_tests"
    NETWORK_SEARCH = "network.search"
    NETWORK_HTTP = "network.http"
    SYSTEM_POWER = "system.power"
    EMBODIMENT_READ = "embodiment.read"
    EMBODIMENT_ACTUATE = "embodiment.actuate"


class PolicyDecision(str, enum.Enum):
    """Policy evaluation decision status."""

    ALLOWED = "ALLOWED"
    DENIED = "DENIED"
    BLOCKED = "BLOCKED"


class ExecutionStatus(str, enum.Enum):
    """Tool execution status result."""

    SUCCESS = "SUCCESS"
    ERROR = "ERROR"
    TIMEOUT = "TIMEOUT"
    REJECTED = "REJECTED"


class ToolSecurityError(Exception):
    """Base exception for tool security violations."""

    pass


class PermissionDeniedError(ToolSecurityError):
    """Raised when an action lacks the required capability."""

    pass


class SecurityBoundaryError(ToolSecurityError):
    """Raised when an operation attempts to breach sandboxed boundaries (traversal, symlink escape)."""

    pass


class CommandBlockedError(ToolSecurityError):
    """Raised when a command violates secondary safety blocklists."""

    pass


class ExecutionTimeoutError(ToolSecurityError):
    """Raised when tool execution exceeds strict timeout limits."""

    pass


@dataclass
class AuditRecord:
    """Immutable audit entry structure."""

    request_id: str
    tool_name: str
    capabilities_required: List[str]
    capabilities_granted: List[str]
    decision: PolicyDecision
    caller_id: str = "agent.nova"
    arguments_summary: Dict[str, Any] = field(default_factory=dict)
    execution_result: ExecutionStatus = ExecutionStatus.REJECTED
    error_message: Optional[str] = None
    duration_ms: float = 0.0
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> Dict[str, Any]:
        """Convert record to dictionary for serialization."""
        data = asdict(self)
        data["decision"] = self.decision.value
        data["execution_result"] = self.execution_result.value
        return data


class ToolAuditLogger:
    """Thread-safe, append-only structured audit logger for all tool invocations."""

    def __init__(self, log_path: Union[str, Path] = "data/security/tool_audit.log"):
        self.log_path = Path(log_path)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def log(self, record: AuditRecord) -> None:
        """Atomically append an audit record to the log file."""
        serialized = json.dumps(record.to_dict(), ensure_ascii=False)
        with self._lock:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(serialized + "\n")
        logger.debug("Audit record written: %s", record.request_id)

    def read_records(self, limit: int = 100) -> List[Dict[str, Any]]:
        """Read recent audit records from log file."""
        if not self.log_path.exists():
            return []
        records = []
        with self._lock:
            with open(self.log_path, "r", encoding="utf-8") as f:
                lines = f.readlines()
                for line in reversed(lines[-limit:]):
                    line = line.strip()
                    if line:
                        try:
                            records.append(json.loads(line))
                        except json.JSONDecodeError:
                            continue
        return records


class ToolPolicyEngine:
    """Enforces zero-trust default-deny capability checks and command blocklists."""

    DEFAULT_BLOCKLIST_PATTERNS: List[re.Pattern] = [
        re.compile(r"\brm\s+-rf\s+[/~]", re.IGNORECASE),
        re.compile(r"\bformat\s+[a-z]:", re.IGNORECASE),
        re.compile(r"\bmkfs\b", re.IGNORECASE),
        re.compile(r"\bdd\s+if=", re.IGNORECASE),
        re.compile(r"\b(shutdown|reboot|init\s+0|init\s+6)\b", re.IGNORECASE),
        re.compile(r"\breg\s+(delete|add)\s+hklm", re.IGNORECASE),
        re.compile(r"\b(:(){ :\|:& };:)\b"),  # fork bomb
        re.compile(r"\bdel\s+/[sfq]\s+[a-z]:\\windows", re.IGNORECASE),
    ]

    def __init__(
        self,
        default_granted_capabilities: Optional[Set[str]] = None,
        custom_blocklist: Optional[List[str]] = None,
        audit_logger: Optional[ToolAuditLogger] = None,
    ):
        self.default_granted_capabilities: Set[str] = (
            default_granted_capabilities if default_granted_capabilities is not None else set()
        )
        self.blocklist_patterns: List[re.Pattern] = list(self.DEFAULT_BLOCKLIST_PATTERNS)
        if custom_blocklist:
            for pat in custom_blocklist:
                self.blocklist_patterns.append(re.compile(pat, re.IGNORECASE))
        self.audit_logger = audit_logger or ToolAuditLogger()

    def check_capabilities(
        self,
        required_capabilities: List[str],
        granted_capabilities: Optional[Set[str]] = None,
    ) -> bool:
        """Check if all required capabilities are present in granted capabilities.
        
        Default-deny: If granted is None or empty, returns False unless required is empty.
        """
        active_granted = (
            granted_capabilities
            if granted_capabilities is not None
            else self.default_granted_capabilities
        )
        for cap in required_capabilities:
            if cap not in active_granted:
                return False
        return True

    def check_command_blocklist(self, command_str: str) -> Optional[str]:
        """Check if command text matches any blocked destructive patterns.
        
        Returns matching pattern string if blocked, or None if clean.
        """
        for pattern in self.blocklist_patterns:
            if pattern.search(command_str):
                return pattern.pattern
        return None

    def evaluate_request(
        self,
        tool_name: str,
        required_capabilities: List[str],
        granted_capabilities: Optional[Set[str]] = None,
        command_payload: Optional[str] = None,
        caller_id: str = "agent.nova",
        arguments_summary: Optional[Dict[str, Any]] = None,
    ) -> AuditRecord:
        """Evaluate a tool invocation request against capabilities and blocklists.
        
        Returns an AuditRecord with decision ALLOWED, DENIED, or BLOCKED.
        """
        req_id = f"req-{uuid.uuid4().hex[:12]}"
        active_granted = (
            granted_capabilities
            if granted_capabilities is not None
            else self.default_granted_capabilities
        )

        # 1. Capability check (Default Deny)
        has_caps = self.check_capabilities(required_capabilities, active_granted)
        if not has_caps:
            missing = [c for c in required_capabilities if c not in active_granted]
            record = AuditRecord(
                request_id=req_id,
                tool_name=tool_name,
                capabilities_required=required_capabilities,
                capabilities_granted=list(active_granted),
                decision=PolicyDecision.DENIED,
                caller_id=caller_id,
                arguments_summary=arguments_summary or {},
                execution_result=ExecutionStatus.REJECTED,
                error_message=f"Missing required capabilities: {', '.join(missing)}",
            )
            self.audit_logger.log(record)
            return record

        # 2. Secondary blocklist check
        if command_payload:
            blocked_pattern = self.check_command_blocklist(command_payload)
            if blocked_pattern:
                record = AuditRecord(
                    request_id=req_id,
                    tool_name=tool_name,
                    capabilities_required=required_capabilities,
                    capabilities_granted=list(active_granted),
                    decision=PolicyDecision.BLOCKED,
                    caller_id=caller_id,
                    arguments_summary=arguments_summary or {},
                    execution_result=ExecutionStatus.REJECTED,
                    error_message=f"Command matched dangerous security blocklist pattern: {blocked_pattern}",
                )
                self.audit_logger.log(record)
                return record

        # 3. Passed policy checks
        record = AuditRecord(
            request_id=req_id,
            tool_name=tool_name,
            capabilities_required=required_capabilities,
            capabilities_granted=list(active_granted),
            decision=PolicyDecision.ALLOWED,
            caller_id=caller_id,
            arguments_summary=arguments_summary or {},
            execution_result=ExecutionStatus.SUCCESS,
        )
        return record
