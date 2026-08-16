"""Universal Model Exporter for Ollama Modelfile and Hugging Face Deployment Bundles.

Generates production export bundles from trained QLoRA candidate adapters.
"""

from __future__ import annotations

import datetime
import json
from pathlib import Path
import shutil
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field


class ExportManifest(BaseModel):
    """Metadata manifest describing exported model artifacts."""
    model_name: str
    base_model: str
    export_format: str  # 'ollama_modelfile' or 'huggingface_bundle'
    created_at: str = Field(default_factory=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat())
    export_path: str
    files: list[str] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class ModelExporter:
    """Universal model export engine for Project NOVA."""

    def __init__(self, export_root: str | Path = "models/exported") -> None:
        self.export_root = Path(export_root)
        self.export_root.mkdir(parents=True, exist_ok=True)

    def export_ollama_modelfile(
        self,
        adapter_dir: Path | str,
        base_model: str = "cognitivecomputations/Dolphin3.0-Qwen2.5-3b",
        model_name: str = "nova-dolphin-web",
        output_file: Optional[Path | str] = None,
        system_prompt: Optional[str] = None,
        temperature: float = 0.3,
    ) -> Path:
        """Generate a valid Ollama Modelfile bundling the adapter and parameters."""
        adapter_path = Path(adapter_dir).resolve()
        target_file = (
            Path(output_file)
            if output_file
            else self.export_root / model_name / "Modelfile"
        )
        target_file.parent.mkdir(parents=True, exist_ok=True)

        sys_prompt = system_prompt or (
            "You are NOVA, a sovereign, self-improving local AI research scientist.\n"
            "Respond factually, logically, and concisely based on grounded research."
        )

        modelfile_content = (
            f"# Project NOVA Ollama Modelfile - Generated {datetime.datetime.now(datetime.timezone.utc).isoformat()}\n"
            f"FROM {base_model}\n"
            f"ADAPTER {adapter_path.as_posix()}\n\n"
            f'TEMPLATE """<|im_start|>system\n{{{{ .System }}}}<|im_end|>\n'
            f"<|im_start|>user\n{{{{ .Prompt }}}}<|im_end|>\n"
            f'<|im_start|>assistant\n{{{{ .Response }}}}<|im_end|>"""\n\n'
            f"PARAMETER temperature {temperature}\n"
            f"PARAMETER top_p 0.9\n"
            f"PARAMETER stop <|im_end|>\n"
            f"PARAMETER stop <|im_start|>\n\n"
            f'SYSTEM """{sys_prompt}"""\n'
        )

        target_file.write_text(modelfile_content, encoding="utf-8")
        return target_file

    def export_hf_bundle(
        self,
        adapter_dir: Path | str,
        base_model: str = "cognitivecomputations/Dolphin3.0-Qwen2.5-3b",
        model_name: str = "nova-dolphin-web",
        output_dir: Optional[Path | str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Path:
        """Package candidate adapter into a standalone Hugging Face / PEFT deployment directory."""
        source_dir = Path(adapter_dir)
        target_dir = (
            Path(output_dir)
            if output_dir
            else self.export_root / model_name / "huggingface"
        )
        target_dir.mkdir(parents=True, exist_ok=True)

        exported_files: list[str] = []

        # Copy existing adapter artifacts if available
        if source_dir.exists() and source_dir.is_dir():
            for item in source_dir.iterdir():
                if item.is_file():
                    dest = target_dir / item.name
                    shutil.copy2(item, dest)
                    exported_files.append(item.name)

        # Ensure adapter_config.json exists
        config_file = target_dir / "adapter_config.json"
        if not config_file.exists():
            cfg = {
                "base_model_name_or_path": base_model,
                "bias": "none",
                "lora_alpha": 16,
                "lora_dropout": 0.05,
                "r": 8,
                "target_modules": ["q_proj", "k_proj", "v_proj", "o_proj"],
                "peft_type": "LORA",
                "task_type": "CAUSAL_LM",
            }
            config_file.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
            exported_files.append("adapter_config.json")

        # Generate README.md card
        readme_file = target_dir / "README.md"
        readme_content = (
            f"# {model_name} (Fine-Tuned Adapter)\n\n"
            f"- **Base Model:** `{base_model}`\n"
            f"- **Architecture:** 4-bit QLoRA\n"
            f"- **Created:** {datetime.datetime.now(datetime.timezone.utc).isoformat()}\n"
            f"- **Pipeline:** Project NOVA Phase 14 Web Ingestion Training Pipeline\n"
        )
        readme_file.write_text(readme_content, encoding="utf-8")
        exported_files.append("README.md")

        # Write export manifest
        manifest = ExportManifest(
            model_name=model_name,
            base_model=base_model,
            export_format="huggingface_bundle",
            export_path=str(target_dir),
            files=exported_files,
            metadata=metadata or {},
        )
        manifest_file = target_dir / "export_manifest.json"
        manifest_file.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")

        return target_dir
