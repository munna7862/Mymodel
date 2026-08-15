"""
Unit and Integration Tests for Environment Discovery (TC-ENV-001 to TC-ENV-005)
"""

import json
from dataclasses import asdict
from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest

from scripts.verify_env import (
    EnvironmentReport,
    GPUExtendedInfo,
    OllamaServiceInfo,
    generate_environment_report,
    get_nvidia_smi_telemetry,
    get_pytorch_info,
    get_system_ram,
    inspect_ollama_daemon,
)


def test_system_ram_detection():
    """Verify get_system_ram returns realistic values (TC-ENV-001)."""
    total, avail = get_system_ram()
    assert total > 0.0, "Total RAM must be greater than 0"
    assert avail > 0.0, "Available RAM must be greater than 0"
    assert avail <= total, "Available RAM cannot exceed total RAM"


def test_nvidia_smi_parsing_mock():
    """Verify nvidia-smi parsing logic handles csv output accurately (TC-ENV-001)."""
    mock_csv_output = "NVIDIA GeForce RTX 3050 Laptop GPU, 591.66, 6144, 1200, 4944, 45, 15.2, 75.0\n"
    mock_smi_header = "NVIDIA-SMI 591.66  Driver Version: 591.66  CUDA Version: 13.1\n"

    def mock_subprocess_run(cmd, *args, **kwargs):
        mock_res = MagicMock()
        mock_res.returncode = 0
        if "--query-gpu=" in "".join(cmd):
            mock_res.stdout = mock_csv_output
        else:
            mock_res.stdout = mock_smi_header
        return mock_res

    with patch("subprocess.run", side_effect=mock_subprocess_run):
        gpu = get_nvidia_smi_telemetry()
        assert gpu is not None
        assert "RTX 3050" in gpu.gpu_name
        assert gpu.driver_version == "591.66"
        assert gpu.cuda_version == "13.1"
        assert gpu.vram_total_mb == 6144.0
        assert gpu.vram_used_mb == 1200.0
        assert gpu.vram_free_mb == 4944.0
        assert gpu.gpu_temperature_c == 45.0
        assert gpu.power_draw_w == 15.2
        assert gpu.power_limit_w == 75.0


def test_nvidia_smi_parsing_fallback():
    """Verify graceful handling when nvidia-smi fails (TC-ENV-004)."""
    with patch("subprocess.run", side_effect=FileNotFoundError("nvidia-smi not found")):
        gpu = get_nvidia_smi_telemetry()
        assert gpu is None


def test_environment_report_schema():
    """Verify environment report matches data structure contract (TC-ENV-005)."""
    report = generate_environment_report()
    assert isinstance(report, EnvironmentReport)
    assert report.python_version != ""
    assert report.os_name != ""
    assert isinstance(report.system_ram_total_gb, float)
    assert isinstance(report.ollama_telemetry, OllamaServiceInfo)

    # Convert to dict and back to verify JSON serializability
    data = asdict(report)
    serialized = json.dumps(data)
    assert len(serialized) > 0
    deserialized = json.loads(serialized)
    assert deserialized["python_version"] == report.python_version
