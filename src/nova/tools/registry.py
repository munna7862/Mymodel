"""Capability-Based Tool Registry for Nova.

Enforces capability checks and structured audit trails before dispatching tool executions.
"""

from __future__ import annotations

import inspect
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Set, Type, Union

from pydantic import BaseModel, Field

from nova.tools.policy import (
    AuditRecord,
    CommandBlockedError,
    ExecutionStatus,
    PermissionDeniedError,
    PolicyDecision,
    ToolCapability,
    ToolPolicyEngine,
    ToolSecurityError,
)

logger = logging.getLogger("nova.tools.registry")


@dataclass
class ToolMetadata:
    """Metadata describing a registered tool and its required capabilities."""

    name: str
    description: str
    required_capabilities: List[str]
    parameters_schema: Dict[str, Any] = field(default_factory=dict)
    version: str = "1.0.0"
    is_sandboxed: bool = True


class BaseTool(ABC):
    """Abstract base class for all sandboxed tools."""

    name: str
    description: str
    required_capabilities: List[str] = []
    parameters_model: Optional[Type[BaseModel]] = None

    @abstractmethod
    def run(self, **kwargs: Any) -> Any:
        """Execute the core tool logic."""
        pass

    def get_metadata(self) -> ToolMetadata:
        """Generate metadata schema for the tool."""
        schema = {}
        if self.parameters_model:
            schema = self.parameters_model.model_json_schema()
        return ToolMetadata(
            name=self.name,
            description=self.description,
            required_capabilities=self.required_capabilities,
            parameters_schema=schema,
        )


class ToolRegistry:
    """Central registry and execution dispatcher for capability-sandboxed tools."""

    def __init__(self, policy_engine: Optional[ToolPolicyEngine] = None):
        self._tools: Dict[str, BaseTool] = {}
        self.policy_engine = policy_engine or ToolPolicyEngine()

    def register(self, tool: BaseTool) -> None:
        """Register a tool instance."""
        if tool.name in self._tools:
            logger.warning("Overwriting registered tool: %s", tool.name)
        self._tools[tool.name] = tool
        logger.info(
            "Registered tool '%s' with capabilities: %s",
            tool.name,
            tool.required_capabilities,
        )

    def unregister(self, tool_name: str) -> bool:
        """Remove a tool from the registry."""
        if tool_name in self._tools:
            del self._tools[tool_name]
            return True
        return False

    def get_tool(self, tool_name: str) -> Optional[BaseTool]:
        """Retrieve a registered tool by name."""
        return self._tools.get(tool_name)

    def list_tools(self) -> List[ToolMetadata]:
        """List metadata for all registered tools."""
        return [tool.get_metadata() for tool in self._tools.values()]

    def list_tool_names(self) -> List[str]:
        """List names of all registered tools."""
        return list(self._tools.keys())

    def execute(
        self,
        tool_name: str,
        arguments: Optional[Dict[str, Any]] = None,
        granted_capabilities: Optional[Set[str]] = None,
        caller_id: str = "agent.nova",
    ) -> Any:
        """Execute a tool with full capability-based policy verification and audit logging.
        
        Raises PermissionDeniedError or ToolSecurityError if authorization fails.
        """
        tool = self.get_tool(tool_name)
        if not tool:
            raise KeyError(f"Tool '{tool_name}' is not registered.")

        args = arguments or {}
        # Prepare command payload summary for secondary security filtering
        command_payload = None
        if "command" in args:
            command_payload = str(args["command"])
        elif "cmd" in args:
            command_payload = str(args["cmd"])

        start_time = time.perf_counter()

        # 1. Evaluate policy (Default-Deny + Blocklists)
        eval_record = self.policy_engine.evaluate_request(
            tool_name=tool.name,
            required_capabilities=tool.required_capabilities,
            granted_capabilities=granted_capabilities,
            command_payload=command_payload,
            caller_id=caller_id,
            arguments_summary={k: str(v)[:100] for k, v in args.items()},
        )

        if eval_record.decision == PolicyDecision.DENIED:
            raise PermissionDeniedError(eval_record.error_message)

        if eval_record.decision == PolicyDecision.BLOCKED:
            raise CommandBlockedError(eval_record.error_message)

        # 2. Execute tool
        try:
            # Validate parameters with pydantic model if defined
            if tool.parameters_model:
                validated_params = tool.parameters_model(**args)
                result = tool.run(**validated_params.model_dump())
            else:
                result = tool.run(**args)

            duration_ms = (time.perf_counter() - start_time) * 1000.0
            eval_record.execution_result = ExecutionStatus.SUCCESS
            eval_record.duration_ms = duration_ms
            self.policy_engine.audit_logger.log(eval_record)
            return result

        except Exception as e:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            eval_record.execution_result = ExecutionStatus.ERROR
            eval_record.error_message = f"{type(e).__name__}: {str(e)}"
            eval_record.duration_ms = duration_ms
            self.policy_engine.audit_logger.log(eval_record)
            raise
