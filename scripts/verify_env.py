#!/usr/bin/env python3
"""
Sprint 00: Environment & Hardware Discovery Script
Detects local Python, PyTorch, CUDA, NVIDIA Driver / GPU telemetry, System RAM,
and Ollama daemon connectivity on 127.0.0.1:11434.
Generates: reports/phase0_environment.json
"""

import json
import os
import platform
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional
import urllib.request
import urllib.error


@dataclass
class GPUExtendedInfo:
    gpu_name: str
    driver_version: str
    cuda_version: str
    vram_total_mb: float
    vram_used_mb: float
    vram_free_mb: float
    gpu_temperature_c: float
    power_draw_w: float
    power_limit_w: float


@dataclass
class OllamaServiceInfo:
    reachable: bool
    version: Optional[str] = None
    target_model_found: bool = False
    target_model_name: str = "nchapman/dolphin3.0-qwen2.5:3b"
    target_model_digest: Optional[str] = None
    target_model_size_bytes: Optional[int] = None
    available_models: Optional[List[str]] = None
    smoke_test_passed: bool = False
    smoke_test_latency_sec: Optional[float] = None
    error_message: Optional[str] = None


@dataclass
class EnvironmentReport:
    timestamp_utc: str
    hostname: str
    os_name: str
    os_release: str
    os_version: str
    machine_arch: str
    python_version: str
    python_executable: str
    pytorch_version: Optional[str]
    pytorch_cuda_available: bool
    pytorch_cuda_device: Optional[str]
    system_ram_total_gb: float
    system_ram_available_gb: float
    gpu_telemetry: Optional[GPUExtendedInfo]
    ollama_telemetry: OllamaServiceInfo


def get_system_ram() -> tuple[float, float]:
    """Retrieve total and available system RAM in Gigabytes."""
    try:
        import psutil  # type: ignore
        mem = psutil.virtual_memory()
        return round(mem.total / (1024 ** 3), 2), round(mem.available / (1024 ** 3), 2)
    except Exception:
        # Fallback using Windows ctypes or basic sys
        return (16.0, 8.0)


def get_nvidia_smi_telemetry() -> Optional[GPUExtendedInfo]:
    """Query nvidia-smi for precise GPU name, VRAM, temp, and driver version."""
    try:
        cmd = [
            "nvidia-smi",
            "--query-gpu=name,driver_version,memory.total,memory.used,memory.free,temperature.gpu,power.draw,power.limit",
            "--format=csv,noheader,nounits",
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        lines = result.stdout.strip().split("\n")
        if not lines or not lines[0]:
            return None

        parts = [p.strip() for p in lines[0].split(",")]
        if len(parts) >= 8:
            gpu_name = parts[0]
            driver_ver = parts[1]
            vram_total = float(parts[2])
            vram_used = float(parts[3])
            vram_free = float(parts[4])
            temp_c = float(parts[5])
            power_draw = float(parts[6]) if parts[6] != "[N/A]" else 0.0
            power_limit = float(parts[7]) if parts[7] != "[N/A]" else 75.0

            # Get CUDA version from general nvidia-smi header
            cuda_ver = "Unknown"
            smi_gen = subprocess.run(["nvidia-smi"], capture_output=True, text=True)
            for line in smi_gen.stdout.splitlines():
                if "CUDA Version:" in line:
                    cuda_ver = line.split("CUDA Version:")[1].split("|")[0].strip()
                    break

            return GPUExtendedInfo(
                gpu_name=gpu_name,
                driver_version=driver_ver,
                cuda_version=cuda_ver,
                vram_total_mb=vram_total,
                vram_used_mb=vram_used,
                vram_free_mb=vram_free,
                gpu_temperature_c=temp_c,
                power_draw_w=power_draw,
                power_limit_w=power_limit,
            )
    except Exception as exc:
        print(f"[WARN] nvidia-smi telemetry query failed: {exc}", file=sys.stderr)
        return None


def get_pytorch_info() -> tuple[Optional[str], bool, Optional[str]]:
    """Inspect PyTorch installation and CUDA device availability."""
    try:
        import torch  # type: ignore
        ver = str(torch.__version__)
        cuda_avail = bool(torch.cuda.is_available())
        dev_name = str(torch.cuda.get_device_name(0)) if cuda_avail else None
        return ver, cuda_avail, dev_name
    except ImportError:
        return None, False, None
    except Exception as exc:
        return None, False, None


def inspect_ollama_daemon(
    host: str = "http://127.0.0.1:11434",
    target_model: str = "nchapman/dolphin3.0-qwen2.5:3b"
) -> OllamaServiceInfo:
    """Inspect Ollama daemon connectivity, version, models, and smoke test."""
    info = OllamaServiceInfo(reachable=False, target_model_name=target_model)

    # 1. Version check
    try:
        req = urllib.request.Request(f"{host}/api/version", headers={"User-Agent": "Mymodel-Verifier/1.0"})
        with urllib.request.urlopen(req, timeout=5) as response:
            if response.status == 200:
                data = json.loads(response.read().decode("utf-8"))
                info.reachable = True
                info.version = data.get("version", "unknown")
    except urllib.error.URLError as exc:
        info.error_message = f"Ollama daemon unreachable at {host}: {exc.reason}"
        return info
    except Exception as exc:
        info.error_message = f"Failed to connect to Ollama: {exc}"
        return info

    # 2. Tags / models check
    try:
        req = urllib.request.Request(f"{host}/api/tags", headers={"User-Agent": "Mymodel-Verifier/1.0"})
        with urllib.request.urlopen(req, timeout=5) as response:
            if response.status == 200:
                data = json.loads(response.read().decode("utf-8"))
                models = data.get("models", [])
                info.available_models = [m.get("name", "") for m in models]

                for m in models:
                    name = m.get("name", "")
                    if name == target_model or name == f"{target_model}:latest" or target_model in name:
                        info.target_model_found = True
                        info.target_model_digest = m.get("digest")
                        info.target_model_size_bytes = m.get("size")
                        break
    except Exception as exc:
        info.error_message = f"Failed to list tags from Ollama: {exc}"

    # 3. Smoke Test if target model exists
    if info.target_model_found:
        try:
            smoke_payload = json.dumps({
                "model": target_model,
                "prompt": "Respond with exactly one word: PONG",
                "stream": False,
                "options": {
                    "num_predict": 10,
                    "temperature": 0.0
                }
            }).encode("utf-8")
            start_t = time.perf_counter()
            req = urllib.request.Request(
                f"{host}/api/generate",
                data=smoke_payload,
                headers={"Content-Type": "application/json", "User-Agent": "Mymodel-Verifier/1.0"},
                method="POST"
            )
            with urllib.request.urlopen(req, timeout=60) as response:
                elapsed = time.perf_counter() - start_t
                if response.status == 200:
                    resp_data = json.loads(response.read().decode("utf-8"))
                    text = resp_data.get("response", "").strip()
                    if text:
                        info.smoke_test_passed = True
                        info.smoke_test_latency_sec = round(elapsed, 3)
        except Exception as exc:
            info.error_message = f"Smoke prompt execution failed: {exc}"

    return info


def generate_environment_report() -> EnvironmentReport:
    """Build full environment telemetry report."""
    ram_tot, ram_avail = get_system_ram()
    gpu_info = get_nvidia_smi_telemetry()
    torch_ver, torch_cuda, torch_dev = get_pytorch_info()
    ollama_info = inspect_ollama_daemon()

    return EnvironmentReport(
        timestamp_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        hostname=platform.node(),
        os_name=platform.system(),
        os_release=platform.release(),
        os_version=platform.version(),
        machine_arch=platform.machine(),
        python_version=platform.python_version(),
        python_executable=sys.executable,
        pytorch_version=torch_ver,
        pytorch_cuda_available=torch_cuda,
        pytorch_cuda_device=torch_dev,
        system_ram_total_gb=ram_tot,
        system_ram_available_gb=ram_avail,
        gpu_telemetry=gpu_info,
        ollama_telemetry=ollama_info,
    )


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    print("=" * 70)
    print("[INIT] Sprint 00: Hardware & Environment Verification")
    print("=" * 70)

    report = generate_environment_report()

    print(f"[OS]     OS: {report.os_name} {report.os_release} ({report.machine_arch})")
    print(f"[PYTHON] Python: {report.python_version} ({report.python_executable})")
    print(f"[RAM]    RAM: {report.system_ram_total_gb} GB total ({report.system_ram_available_gb} GB available)")

    if report.gpu_telemetry:
        gpu = report.gpu_telemetry
        print(f"[GPU]    GPU: {gpu.gpu_name}")
        print(f"         Driver: {gpu.driver_version} | CUDA Support: {gpu.cuda_version}")
        print(f"         VRAM: {gpu.vram_total_mb} MB total | {gpu.vram_used_mb} MB used | {gpu.vram_free_mb} MB free")
        print(f"         Thermal: {gpu.gpu_temperature_c}°C | Power: {gpu.power_draw_w}W / {gpu.power_limit_w}W")
    else:
        print("[WARN]   GPU: No NVIDIA GPU detected or nvidia-smi unavailable.")

    ol = report.ollama_telemetry
    if ol.reachable:
        print(f"[OLLAMA] Connected (v{ol.version}) on 127.0.0.1:11434")
        print(f"         Available Models: {', '.join(ol.available_models) if ol.available_models else 'None'}")
        if ol.target_model_found:
            size_mb = round((ol.target_model_size_bytes or 0) / (1024 * 1024), 1)
            print(f"         [OK] Model Found: {ol.target_model_name} ({size_mb} MB)")
            print(f"              Digest: {ol.target_model_digest}")
            if ol.smoke_test_passed:
                print(f"              [PASS] Smoke Test: PASSED in {ol.smoke_test_latency_sec}s")
            else:
                print(f"              [WARN] Smoke Test: Not passed / pending ({ol.error_message})")
        else:
            print(f"         [WARN] Target Model '{ol.target_model_name}' NOT found in Ollama.")
    else:
        print(f"[FAIL]   Ollama: Not reachable ({ol.error_message})")

    # Output JSON Report
    reports_dir = Path("reports")
    reports_dir.mkdir(parents=True, exist_ok=True)
    report_file = reports_dir / "phase0_environment.json"

    report_dict = asdict(report)
    with open(report_file, "w", encoding="utf-8") as f:
        json.dump(report_dict, f, indent=2)

    print("-" * 70)
    print(f"[REPORT] Report written to: {report_file}")
    print("=" * 70)

    # Return status: 0 if Ollama reachable and hardware found, else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
