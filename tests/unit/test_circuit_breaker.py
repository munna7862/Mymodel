"""Unit tests for LoopCircuitBreaker and Anti-Loop Guards (Suite 26.2)."""

import pytest
from nova.agent.circuit_breaker import (
    CircuitBreakerTriggeredError,
    LoopCircuitBreaker,
)
from nova.agent.schemas import CyclicPlanError, PlanDAG, PlanStep


def test_circuit_breaker_signature_hashing() -> None:
    # Arrange & Act
    sig1 = LoopCircuitBreaker.compute_call_signature("web_search", {"query": "deep learning", "limit": 5})
    sig2 = LoopCircuitBreaker.compute_call_signature("web_search", {"limit": 5, "query": "deep learning"})
    sig3 = LoopCircuitBreaker.compute_call_signature("web_search", {"query": "reinforcement learning"})

    # Assert
    assert sig1 == sig2  # Key order invariance
    assert sig1 != sig3


def test_circuit_breaker_repetition_threshold() -> None:
    # Arrange
    cb = LoopCircuitBreaker(max_repeated_calls=3)

    # Act & Assert
    cb.record_invocation("filesystem_read", {"path": "data.txt"})
    cb.record_invocation("filesystem_read", {"path": "data.txt"})

    with pytest.raises(CircuitBreakerTriggeredError) as exc_info:
        cb.record_invocation("filesystem_read", {"path": "data.txt"})
    assert "Anti-loop circuit breaker tripped" in str(exc_info.value)


def test_circuit_breaker_consecutive_failure_threshold() -> None:
    # Arrange
    cb = LoopCircuitBreaker(consecutive_failure_threshold=3)

    # Act & Assert
    cb.record_failure("Error 1")
    cb.record_failure("Error 2")
    cb.record_success()  # Resets counter
    cb.record_failure("Error 3")
    cb.record_failure("Error 4")

    with pytest.raises(CircuitBreakerTriggeredError) as exc_info:
        cb.record_failure("Error 5")
    assert "Failure cascade circuit breaker tripped" in str(exc_info.value)


def test_circuit_breaker_max_total_steps() -> None:
    # Arrange
    cb = LoopCircuitBreaker(max_total_steps=4)

    # Act & Assert
    for i in range(4):
        cb.record_invocation(f"tool_{i}", {"arg": i})

    with pytest.raises(CircuitBreakerTriggeredError) as exc_info:
        cb.record_invocation("tool_overflow", {"arg": 99})
    assert "Exceeded maximum allowed total steps limit" in str(exc_info.value)


def test_circuit_breaker_cycle_detection() -> None:
    # Arrange
    plan = PlanDAG(plan_id="plan_cyclic", goal="Cyclic test")
    step1 = PlanStep(
        step_id="step_1",
        title="Step 1",
        tool_name="tool_a",
        dependencies=["step_2"],
    )
    step2 = PlanStep(
        step_id="step_2",
        title="Step 2",
        tool_name="tool_b",
        dependencies=["step_1"],
    )
    plan.steps = {"step_1": step1, "step_2": step2}
    cb = LoopCircuitBreaker()

    # Act & Assert
    with pytest.raises(CyclicPlanError) as exc_info:
        cb.check_dag_cycles(plan)
    assert "Cyclic dependency detected" in str(exc_info.value)
