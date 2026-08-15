"""Unit Test Suite for Nova Capability-Based Sandboxed Tools & Embodiment Interfaces."""

import json
import os
import sys
import tempfile
from pathlib import Path
import pytest

from nova.embodiment import (
    ActuatorCommand,
    EmbodimentManager,
    MockAudioProvider,
    MockSensorProvider,
    MockVisionProvider,
    PhysicalActuationDisabledError,
    SafeSimulatedActuatorProvider,
)
from nova.tools import (
    CommandBlockedError,
    ExecutionStatus,
    ExecutionTimeoutError,
    HttpRequestTool,
    ListDirectoryTool,
    PathResolver,
    PermissionDeniedError,
    PolicyDecision,
    ReadFileTool,
    SandboxedShellTool,
    SecurityBoundaryError,
    ToolAuditLogger,
    ToolCapability,
    ToolPolicyEngine,
    ToolRegistry,
    ToolSecurityError,
    WebSearchTool,
    WriteFileTool,
)


@pytest.fixture
def temp_workspace(tmp_path):
    """Provides an isolated temporary workspace directory."""
    ws = tmp_path / "sandbox_workspace"
    ws.mkdir(parents=True, exist_ok=True)
    return ws


@pytest.fixture
def audit_log_path(tmp_path):
    """Provides an isolated audit log path."""
    log_file = tmp_path / "test_audit.log"
    return log_file


@pytest.fixture
def policy_engine(audit_log_path):
    """Policy engine with clean audit logger."""
    logger = ToolAuditLogger(log_path=audit_log_path)
    return ToolPolicyEngine(audit_logger=logger)


@pytest.fixture
def tool_registry(policy_engine, temp_workspace):
    """Pre-configured registry with sandboxed tools."""
    registry = ToolRegistry(policy_engine=policy_engine)
    registry.register(ReadFileTool(workspace_root=temp_workspace))
    registry.register(WriteFileTool(workspace_root=temp_workspace))
    registry.register(ListDirectoryTool(workspace_root=temp_workspace))
    registry.register(SandboxedShellTool(workspace_root=temp_workspace))
    registry.register(WebSearchTool())
    registry.register(HttpRequestTool())
    return registry


# ===========================================================================
# 1. Tool Policy & Capability Checks (Story 19.1)
# ===========================================================================

def test_policy_default_deny(policy_engine):
    """Verify default-deny when no capabilities are granted."""
    record = policy_engine.evaluate_request(
        tool_name="workspace_read_file",
        required_capabilities=[ToolCapability.WORKSPACE_READ.value],
        granted_capabilities=set(),
    )
    assert record.decision == PolicyDecision.DENIED
    assert "Missing required capabilities" in (record.error_message or "")


def test_policy_granted_capability(policy_engine):
    """Verify allowed request when capability is granted."""
    record = policy_engine.evaluate_request(
        tool_name="workspace_read_file",
        required_capabilities=[ToolCapability.WORKSPACE_READ.value],
        granted_capabilities={ToolCapability.WORKSPACE_READ.value},
    )
    assert record.decision == PolicyDecision.ALLOWED
    assert record.execution_result == ExecutionStatus.SUCCESS


def test_policy_command_blocklist(policy_engine):
    """Verify secondary blocklist blocks destructive system commands."""
    record = policy_engine.evaluate_request(
        tool_name="workspace_execute_command",
        required_capabilities=[ToolCapability.WORKSPACE_EXECUTE_PYTHON.value],
        granted_capabilities={ToolCapability.WORKSPACE_EXECUTE_PYTHON.value},
        command_payload="rm -rf /",
    )
    assert record.decision == PolicyDecision.BLOCKED
    assert "security blocklist" in (record.error_message or "")


def test_audit_logger_persistence(audit_log_path, policy_engine):
    """Verify audit logger writes structured JSON entries to file."""
    logger = policy_engine.audit_logger
    assert logger.log_path == audit_log_path

    policy_engine.evaluate_request(
        tool_name="test_tool",
        required_capabilities=["workspace.read"],
        granted_capabilities=set(),
    )
    records = logger.read_records(limit=10)
    assert len(records) >= 1
    assert records[0]["tool_name"] == "test_tool"
    assert records[0]["decision"] == "DENIED"


# ===========================================================================
# 2. Tool Registry & Authorization Wrapper (Story 19.1)
# ===========================================================================

def test_registry_registration_and_metadata(tool_registry):
    """Verify registered tools export proper metadata schemas."""
    tools = tool_registry.list_tools()
    names = [t.name for t in tools]
    assert "workspace_read_file" in names
    assert "workspace_write_file" in names
    assert "workspace_execute_command" in names
    assert "web_search" in names
    assert "http_request" in names


def test_registry_execute_unauthorized_raises(tool_registry):
    """Verify executing tool without capability raises PermissionDeniedError."""
    with pytest.raises(PermissionDeniedError) as exc_info:
        tool_registry.execute(
            tool_name="workspace_read_file",
            arguments={"path": "test.txt"},
            granted_capabilities=set(),
        )
    assert "Missing required capabilities" in str(exc_info.value)


def test_registry_execute_nonexistent_tool(tool_registry):
    """Verify requesting non-existent tool raises KeyError."""
    with pytest.raises(KeyError):
        tool_registry.execute(tool_name="invalid_tool_name")


# ===========================================================================
# 3. Filesystem Sandboxing (Story 19.2)
# ===========================================================================

def test_filesystem_write_and_read(tool_registry, temp_workspace):
    """Verify authorized safe file write and read inside workspace."""
    caps = {ToolCapability.WORKSPACE_READ.value, ToolCapability.WORKSPACE_WRITE.value}
    
    # Write file
    write_res = tool_registry.execute(
        tool_name="workspace_write_file",
        arguments={"path": "sub/doc.txt", "content": "Hello Sandboxed Nova!"},
        granted_capabilities=caps,
    )
    assert write_res["bytes_written"] == len("Hello Sandboxed Nova!")

    # Read file
    content = tool_registry.execute(
        tool_name="workspace_read_file",
        arguments={"path": "sub/doc.txt"},
        granted_capabilities=caps,
    )
    assert content == "Hello Sandboxed Nova!"


def test_filesystem_traversal_attack_blocked(temp_workspace):
    """Verify directory traversal attempts raise SecurityBoundaryError."""
    resolver = PathResolver(workspace_root=temp_workspace)
    with pytest.raises(SecurityBoundaryError):
        resolver.resolve_safe_path("../../outside.txt")


def test_filesystem_absolute_escape_blocked(temp_workspace):
    """Verify absolute path outside workspace raises SecurityBoundaryError."""
    resolver = PathResolver(workspace_root=temp_workspace)
    outside_dir = temp_workspace.parent / "forbidden.txt"
    with pytest.raises(SecurityBoundaryError):
        resolver.resolve_safe_path(str(outside_dir))


def test_filesystem_list_directory(tool_registry, temp_workspace):
    """Verify list directory returns structured files within boundary."""
    caps = {ToolCapability.WORKSPACE_READ.value, ToolCapability.WORKSPACE_WRITE.value}
    tool_registry.execute(
        tool_name="workspace_write_file",
        arguments={"path": "file1.txt", "content": "1"},
        granted_capabilities=caps,
    )
    tool_registry.execute(
        tool_name="workspace_write_file",
        arguments={"path": "file2.txt", "content": "2"},
        granted_capabilities=caps,
    )

    items = tool_registry.execute(
        tool_name="workspace_list_dir",
        arguments={"path": "."},
        granted_capabilities=caps,
    )
    names = [i["name"] for i in items]
    assert "file1.txt" in names
    assert "file2.txt" in names


# ===========================================================================
# 4. Shell Execution Sandboxing (Story 19.3)
# ===========================================================================

def test_shell_execute_python_command(tool_registry):
    """Verify sandboxed python subprocess execution."""
    caps = {ToolCapability.WORKSPACE_EXECUTE_PYTHON.value}
    res = tool_registry.execute(
        tool_name="workspace_execute_command",
        arguments={
            "command": [sys.executable, "-c", "print('subprocess output ok')"],
        },
        granted_capabilities=caps,
    )
    assert res["exit_code"] == 0
    assert "subprocess output ok" in res["stdout"]


def test_shell_unauthorized_binary_blocked(temp_workspace):
    """Verify unauthorized binary execution is rejected."""
    tool = SandboxedShellTool(workspace_root=temp_workspace)
    with pytest.raises(ToolSecurityError) as exc_info:
        tool.run(command=["curl", "https://example.com"])
    assert "is not permitted" in str(exc_info.value)


def test_shell_timeout_enforced(temp_workspace):
    """Verify long-running commands trigger ExecutionTimeoutError."""
    tool = SandboxedShellTool(workspace_root=temp_workspace, default_timeout=0.5)
    with pytest.raises(ExecutionTimeoutError):
        tool.run(
            command=[sys.executable, "-c", "import time; time.sleep(2.0)"],
            timeout_seconds=0.3,
        )


def test_shell_output_truncation(temp_workspace):
    """Verify output exceeding max limit is truncated cleanly."""
    tool = SandboxedShellTool(workspace_root=temp_workspace)
    res = tool.run(
        command=[sys.executable, "-c", "print('A' * 2000)"],
        max_output_chars=500,
    )
    assert res["truncated"] is True
    assert len(res["stdout"]) < 700
    assert "[TRUNCATED:" in res["stdout"]


def test_shell_env_sanitization(temp_workspace, monkeypatch):
    """Verify secret environment variables are stripped from subprocess."""
    monkeypatch.setenv("SECRET_API_KEY", "super_secret_token_xyz")
    tool = SandboxedShellTool(workspace_root=temp_workspace)
    res = tool.run(
        command=[sys.executable, "-c", "import os; print(os.environ.get('SECRET_API_KEY', 'NONE'))"],
    )
    assert "NONE" in res["stdout"]


# ===========================================================================
# 5. Network Safety & Capability Separation (Story 19.4)
# ===========================================================================

def test_web_search_with_search_capability(tool_registry):
    """Verify web search succeeds with network.search capability."""
    res = tool_registry.execute(
        tool_name="web_search",
        arguments={"query": "quantum neural networks", "max_results": 3},
        granted_capabilities={ToolCapability.NETWORK_SEARCH.value},
    )
    assert len(res) <= 3
    assert "quantum neural networks" in res[0]["title"]


def test_web_search_denied_without_capability(tool_registry):
    """Verify search is denied without network.search capability."""
    with pytest.raises(PermissionDeniedError):
        tool_registry.execute(
            tool_name="web_search",
            arguments={"query": "test query"},
            granted_capabilities=set(),
        )


def test_http_request_denied_with_only_search_capability(tool_registry):
    """Verify arbitrary HTTP request is denied if only search capability is granted."""
    with pytest.raises(PermissionDeniedError):
        tool_registry.execute(
            tool_name="http_request",
            arguments={"url": "https://api.github.com"},
            granted_capabilities={ToolCapability.NETWORK_SEARCH.value},
        )


def test_http_request_forbidden_metadata_ip(tool_registry):
    """Verify private/cloud metadata IP is blocked."""
    caps = {ToolCapability.NETWORK_HTTP.value}
    with pytest.raises(SecurityBoundaryError) as exc_info:
        tool_registry.execute(
            tool_name="http_request",
            arguments={"url": "http://169.254.169.254/latest/meta-data/"},
            granted_capabilities=caps,
        )
    assert "forbidden" in str(exc_info.value).lower()


def test_http_request_disallowed_protocol(tool_registry):
    """Verify non-HTTP protocols are rejected."""
    caps = {ToolCapability.NETWORK_HTTP.value}
    with pytest.raises(SecurityBoundaryError) as exc_info:
        tool_registry.execute(
            tool_name="http_request",
            arguments={"url": "file:///etc/passwd"},
            granted_capabilities=caps,
        )
    assert "protocol" in str(exc_info.value).lower()


# ===========================================================================
# 6. Embodiment Provider Interfaces (Story 19.5)
# ===========================================================================

def test_mock_vision_provider():
    """Verify MockVisionProvider frame generation."""
    provider = MockVisionProvider(width=1280, height=720)
    frame = provider.capture_frame()
    assert frame.width == 1280
    assert frame.height == 720
    assert frame.data_format == "rgb24"
    assert provider.get_resolution() == (1280, 720)


def test_mock_audio_provider():
    """Verify MockAudioProvider audio capture and synthesis."""
    provider = MockAudioProvider()
    buf = provider.capture_audio(duration_ms=500.0)
    assert buf.sample_rate_hz == 16000
    assert buf.duration_ms == 500.0

    synth = provider.synthesize_speech("System online")
    assert synth.metadata["text"] == "System online"


def test_mock_sensor_provider():
    """Verify MockSensorProvider telemetry readings."""
    provider = MockSensorProvider()
    sensors = provider.list_sensors()
    assert "imu_main" in sensors
    assert "battery_main" in sensors

    telemetry = provider.read_telemetry()
    assert len(telemetry) >= 2


def test_safe_actuator_dry_run_allowed():
    """Verify simulated dry-run actuator execution succeeds."""
    provider = SafeSimulatedActuatorProvider(allow_physical_actuation=False)
    cmd = ActuatorCommand(
        actuator_id="arm_joint_1",
        action_name="rotate",
        parameters={"angle": 45.0},
        is_dry_run=True,
    )
    result = provider.execute_action(cmd)
    assert result.success is True
    assert result.is_simulated is True


def test_physical_actuation_disabled_error():
    """Verify attempting real-world physical actuation raises PhysicalActuationDisabledError."""
    provider = SafeSimulatedActuatorProvider(allow_physical_actuation=False)
    cmd = ActuatorCommand(
        actuator_id="motor_left",
        action_name="drive_forward",
        parameters={"speed": 1.0},
        is_dry_run=False,
    )
    with pytest.raises(PhysicalActuationDisabledError) as exc_info:
        provider.execute_action(cmd)
    assert "disabled in this phase" in str(exc_info.value)


def test_embodiment_manager_health():
    """Verify EmbodimentManager coordinates all providers safely."""
    manager = EmbodimentManager()
    health = manager.get_system_health()
    assert "vision_resolution" in health
    assert "sensors_available" in health
    assert health["actuator_safety"]["physical_actuation_enabled"] is False
