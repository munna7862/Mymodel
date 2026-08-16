"""Unit tests for Universal Model Exporter (Story 22.4)."""

import json
from pathlib import Path
import pytest

from nova.training.exporter import ModelExporter


def test_export_ollama_modelfile(tmp_path: Path):
    """TC-22.4.03: Generates valid Ollama Modelfile bundling base model and adapter."""
    adapter_dir = tmp_path / "test_adapter"
    adapter_dir.mkdir(parents=True, exist_ok=True)
    (adapter_dir / "adapter_config.json").write_text("{}", encoding="utf-8")

    exporter = ModelExporter(export_root=tmp_path / "exported")
    modelfile_path = exporter.export_ollama_modelfile(
        adapter_dir=adapter_dir,
        base_model="cognitivecomputations/Dolphin3.0-Qwen2.5-3b",
        model_name="nova-web-adapter",
    )

    assert modelfile_path.exists()
    content = modelfile_path.read_text(encoding="utf-8")
    assert "FROM cognitivecomputations/Dolphin3.0-Qwen2.5-3b" in content
    assert "ADAPTER" in content
    assert "TEMPLATE" in content
    assert "SYSTEM" in content


def test_export_hf_bundle(tmp_path: Path):
    """TC-22.4.04: Packages candidate adapter into a standalone Hugging Face / PEFT directory."""
    adapter_dir = tmp_path / "test_adapter_hf"
    adapter_dir.mkdir(parents=True, exist_ok=True)
    (adapter_dir / "adapter_config.json").write_text('{"peft_type": "LORA"}', encoding="utf-8")
    (adapter_dir / "adapter_model.safetensors").write_text("BIN_WEIGHTS", encoding="utf-8")

    exporter = ModelExporter(export_root=tmp_path / "exported")
    bundle_dir = exporter.export_hf_bundle(
        adapter_dir=adapter_dir,
        base_model="cognitivecomputations/Dolphin3.0-Qwen2.5-3b",
        model_name="nova-web-adapter",
        metadata={"sprint": 22},
    )

    assert bundle_dir.exists()
    assert (bundle_dir / "adapter_config.json").exists()
    assert (bundle_dir / "adapter_model.safetensors").exists()
    assert (bundle_dir / "README.md").exists()
    assert (bundle_dir / "export_manifest.json").exists()

    manifest_data = json.loads((bundle_dir / "export_manifest.json").read_text(encoding="utf-8"))
    assert manifest_data["model_name"] == "nova-web-adapter"
    assert manifest_data["export_format"] == "huggingface_bundle"
