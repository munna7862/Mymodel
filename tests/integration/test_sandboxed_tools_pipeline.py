"""Integration Test Suite for Nova Sandboxed Tools Pipeline & Role Capabilities."""

import json
from pathlib import Path
import pytest

from nova.embodiment import EmbodimentManager
from nova.tools import (
    HttpRequestTool,
    ListDirectoryTool,
    PermissionDeniedError,
    ReadFileTool,
    SandboxedShellTool,
    ToolAuditLogger,
    ToolCapability,
    ToolPolicyEngine,
    ToolRegistry,
    WebSearchTool,
    WriteFileTool,
)


@pytest.fixture
def integrated_environment(tmp_path):
    """Sets up an end-to-end sandboxed workspace, registry, and audit system."""
    ws = tmp_path / "agent_workspace"
    ws.mkdir(parents=True, exist_ok=True)
    audit_file = tmp_path / "pipeline_audit.log"

    logger = ToolAuditLogger(log_path=audit_file)
    policy = ToolPolicyEngine(audit_logger=logger)
    registry = ToolRegistry(policy_engine=policy)

    registry.register(ReadFileTool(workspace_root=ws))
    registry.register(WriteFileTool(workspace_root=ws))
    registry.register(ListDirectoryTool(workspace_root=ws))
    registry.register(SandboxedShellTool(workspace_root=ws))
    registry.register(WebSearchTool())
    registry.register(HttpRequestTool())

    return {
        "workspace": ws,
        "audit_file": audit_file,
        "policy": policy,
        "registry": registry,
        "logger": logger,
    }


def test_researcher_agent_pipeline(integrated_environment):
    """Simulate a researcher agent workflow with search and read permissions."""
    env = integrated_environment
    registry = env["registry"]
    researcher_caps = {
        ToolCapability.WORKSPACE_READ.value,
        ToolCapability.NETWORK_SEARCH.value,
    }

    # 1. Search documentation
    search_results = registry.execute(
        tool_name="web_search",
        arguments={"query": "quantum state vector", "max_results": 2},
        granted_capabilities=researcher_caps,
        caller_id="agent.researcher",
    )
    assert len(search_results) == 2

    # 2. Attempt unauthorized filesystem write (should fail)
    with pytest.raises(PermissionDeniedError):
        registry.execute(
            tool_name="workspace_write_file",
            arguments={"path": "report.txt", "content": "Findings"},
            granted_capabilities=researcher_caps,
            caller_id="agent.researcher",
        )

    # 3. Check audit log has both operations recorded accurately
    records = env["logger"].read_records()
    assert len(records) == 2
    assert records[0]["decision"] == "DENIED"  # Most recent
    assert records[1]["decision"] == "ALLOWED"


def test_developer_agent_pipeline(integrated_environment):
    """Simulate a developer agent writing code, reading directory, and running tests."""
    env = integrated_environment
    registry = env["registry"]
    dev_caps = {
        ToolCapability.WORKSPACE_READ.value,
        ToolCapability.WORKSPACE_WRITE.value,
        ToolCapability.WORKSPACE_EXECUTE_PYTHON.value,
    }

    # 1. Write helper python module
    code = "def add(a, b): return a + b\nprint(f'Sum: {add(2, 3)}')\n"
    registry.execute(
        tool_name="workspace_write_file",
        arguments={"path": "math_helper.py", "content": code},
        granted_capabilities=dev_caps,
        caller_id="agent.dev",
    )

    # 2. List directory to verify file presence
    items = registry.execute(
        tool_name="workspace_list_dir",
        arguments={"path": "."},
        granted_capabilities=dev_caps,
        caller_id="agent.dev",
    )
    assert any(i["name"] == "math_helper.py" for i in items)

    # 3. Execute python script in sandboxed subprocess
    import sys
    run_res = registry.execute(
        tool_name="workspace_execute_command",
        arguments={"command": [sys.executable, "math_helper.py"]},
        granted_capabilities=dev_caps,
        caller_id="agent.dev",
    )
    assert run_res["exit_code"] == 0
    assert "Sum: 5" in run_res["stdout"]


def test_embodiment_integrated_manager():
    """Verify full embodiment lifecycle with multimodal simulated providers."""
    manager = EmbodimentManager()
    frame = manager.vision.capture_frame()
    assert frame.width > 0

    audio = manager.audio.capture_audio(duration_ms=100.0)
    assert audio.sample_rate_hz > 0

    telemetry = manager.sensor.read_telemetry()
    assert len(telemetry) >= 2

    health = manager.get_system_health()
    assert health["actuator_safety"]["safety_interlock"] == "ACTIVE_SIMULATION_ONLY"
