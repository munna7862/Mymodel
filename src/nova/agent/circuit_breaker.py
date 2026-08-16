"""Anti-loop circuit breaker and cyclical dependency guard for tool execution DAGs."""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any, Dict, List, Optional, Set

from nova.agent.schemas import CyclicPlanError, PlanDAG

logger = logging.getLogger("nova.agent.circuit_breaker")


class CircuitBreakerTriggeredError(Exception):
    """Raised when an anti-loop circuit breaker trips due to repetition or excessive failures."""
    pass


class StepExecutionError(Exception):
    """Raised when an individual tool step in a DAG fails execution."""
    pass


class LoopCircuitBreaker:
    """Detects infinite loops, repeated tool calls with identical arguments, and failure cascades."""

    def __init__(
        self,
        max_repeated_calls: int = 3,
        consecutive_failure_threshold: int = 3,
        max_total_steps: int = 20,
    ) -> None:
        self.max_repeated_calls = max_repeated_calls
        self.consecutive_failure_threshold = consecutive_failure_threshold
        self.max_total_steps = max_total_steps

        self._call_history: List[str] = []
        self._call_counts: Dict[str, int] = {}
        self._consecutive_failures: int = 0
        self._total_executed_steps: int = 0

    @staticmethod
    def compute_call_signature(tool_name: str, arguments: Dict[str, Any]) -> str:
        """Compute a deterministic hash for a tool invocation."""
        try:
            serialized_args = json.dumps(arguments, sort_keys=True, default=str)
        except Exception:
            serialized_args = str(sorted(arguments.items()))
        raw = f"{tool_name}:{serialized_args}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def record_invocation(self, tool_name: str, arguments: Optional[Dict[str, Any]] = None) -> str:
        """Record a tool invocation and check against loop thresholds.
        
        Raises:
            CircuitBreakerTriggeredError: If repetition or max step threshold is exceeded.
        """
        args = arguments or {}
        sig = self.compute_call_signature(tool_name, args)

        self._total_executed_steps += 1
        if self._total_executed_steps > self.max_total_steps:
            raise CircuitBreakerTriggeredError(
                f"Execution aborted: Exceeded maximum allowed total steps limit ({self.max_total_steps})."
            )

        count = self._call_counts.get(sig, 0) + 1
        self._call_counts[sig] = count
        self._call_history.append(sig)

        if count >= self.max_repeated_calls:
            raise CircuitBreakerTriggeredError(
                f"Anti-loop circuit breaker tripped: Tool '{tool_name}' invoked {count} times "
                f"with identical arguments (exceeded max_repeated_calls={self.max_repeated_calls})."
            )

        return sig

    def record_success(self) -> None:
        """Reset consecutive failure counter after successful step execution."""
        self._consecutive_failures = 0

    def record_failure(self, error_message: str) -> None:
        """Record a step failure and verify failure cascade thresholds.
        
        Raises:
            CircuitBreakerTriggeredError: If consecutive failure threshold is exceeded.
        """
        self._consecutive_failures += 1
        logger.warning(
            "Step failed (consecutive failures: %d/%d): %s",
            self._consecutive_failures,
            self.consecutive_failure_threshold,
            error_message,
        )

        if self._consecutive_failures >= self.consecutive_failure_threshold:
            raise CircuitBreakerTriggeredError(
                f"Failure cascade circuit breaker tripped: {self._consecutive_failures} "
                f"consecutive tool failures reached threshold ({self.consecutive_failure_threshold}). "
                f"Last error: {error_message}"
            )

    def check_dag_cycles(self, plan: PlanDAG) -> None:
        """Verify that the PlanDAG contains no circular dependencies."""
        plan.validate_acyclic()

    def reset(self) -> None:
        """Reset all circuit breaker counters and call history."""
        self._call_history.clear()
        self._call_counts.clear()
        self._consecutive_failures = 0
        self._total_executed_steps = 0
