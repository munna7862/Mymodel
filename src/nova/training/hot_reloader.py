"""Zero-Downtime Ollama Hot-Reloading Engine.

Bridges newly promoted champion LoRA adapters directly into the live Ollama daemon
via Modelfile compilation, warm-up probing, and atomic runtime pointer updates.
"""

from __future__ import annotations

import asyncio
import datetime
import logging
import re
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple, Union

import httpx

from nova.training.models import HotReloadResult, ModelfileConfig

logger = logging.getLogger(__name__)


class ModelfileGenerator:
    """Compiles structured configuration into valid Ollama Modelfile syntax."""

    @staticmethod
    def generate(config: ModelfileConfig) -> str:
        """Generate Modelfile text from configuration with security validation."""
        lines = []

        # Base model
        base = config.base_model.strip()
        if not base:
            raise ValueError("Base model name cannot be empty.")
        lines.append(f"FROM {base}")

        # Adapter path
        if config.adapter_path:
            adapter = config.adapter_path.strip()
            # Path traversal check
            if ".." in adapter:
                raise ValueError(f"Path traversal detected in adapter path: {adapter}")
            lines.append(f"ADAPTER {adapter}")

        # Template
        if config.template:
            lines.append(f'TEMPLATE """{config.template}"""')

        # System prompt
        if config.system_prompt:
            lines.append(f'SYSTEM """{config.system_prompt}"""')

        # Parameters
        for key, val in sorted(config.parameters.items()):
            lines.append(f"PARAMETER {key} {val}")

        return "\n".join(lines) + "\n"


class OllamaHotReloader:
    """Manages asynchronous Ollama model creation, warm-up validation, and zero-downtime hot-reloading."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        timeout_seconds: float = 60.0,
        client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self._external_client = client is not None
        self._client: Optional[httpx.AsyncClient] = client

    def _get_client(self) -> httpx.AsyncClient:
        if self._external_client and self._client is not None:
            return self._client
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=httpx.Timeout(self.timeout_seconds),
            )
        return self._client

    async def close(self) -> None:
        """Close internal HTTP client if owned."""
        if not self._external_client and self._client is not None and not self._client.is_closed:
            await self._client.aclose()

    async def create_model(
        self,
        model_tag: str,
        modelfile_content: str,
    ) -> bool:
        """Create or update a model in Ollama using raw Modelfile content via POST /api/create."""
        client = self._get_client()
        payload = {
            "name": model_tag,
            "modelfile": modelfile_content,
            "stream": False,
        }
        logger.info("Creating/Updating Ollama model tag '%s'", model_tag)
        response = await client.post("/api/create", json=payload)
        if response.status_code != 200:
            err_text = response.text
            logger.error("Failed to create model in Ollama (%d): %s", response.status_code, err_text)
            raise RuntimeError(f"Ollama model creation failed with status {response.status_code}: {err_text}")
        return True

    async def warm_up_probe(
        self,
        model_tag: str,
        test_prompt: str = "System diagnostic check. Respond with OK.",
        max_latency_ms: float = 15000.0,
    ) -> Tuple[bool, float, Optional[str]]:
        """Send a test probe to verify model inference responsiveness and measure warm-up latency."""
        client = self._get_client()
        start = time.perf_counter()
        try:
            payload = {
                "model": model_tag,
                "prompt": test_prompt,
                "stream": False,
                "options": {
                    "num_predict": 32,
                    "temperature": 0.1,
                },
            }
            response = await client.post("/api/generate", json=payload)
            elapsed_ms = (time.perf_counter() - start) * 1000.0

            if response.status_code != 200:
                return False, elapsed_ms, f"Probe returned HTTP {response.status_code}: {response.text}"

            data = response.json()
            resp_text = data.get("response", "").strip()
            if not resp_text:
                return False, elapsed_ms, "Warm-up probe returned empty response"

            if elapsed_ms > max_latency_ms:
                return False, elapsed_ms, f"Warm-up probe latency {elapsed_ms:.1f}ms exceeded limit {max_latency_ms:.1f}ms"

            logger.info("Warm-up probe passed for '%s' in %.1fms", model_tag, elapsed_ms)
            return True, elapsed_ms, None

        except Exception as e:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            logger.warning("Warm-up probe failed for '%s': %s", model_tag, e)
            return False, elapsed_ms, str(e)

    async def hot_reload(
        self,
        model_tag: str,
        modelfile_config: ModelfileConfig,
        orchestrator: Optional[Any] = None,
        provider: Optional[Any] = None,
        max_probe_latency_ms: float = 15000.0,
    ) -> HotReloadResult:
        """Execute full zero-downtime hot-reload sequence.
        
        1. Compile Modelfile.
        2. Create/update model in Ollama daemon.
        3. Execute warm-up probe.
        4. If verified, atomically switch active model pointer in Orchestrator & Provider.
        """
        start_time = datetime.datetime.now(datetime.timezone.utc).isoformat()
        try:
            # 1. Compile Modelfile
            modelfile_content = ModelfileGenerator.generate(modelfile_config)

            # 2. Asynchronously create model tag in Ollama
            await self.create_model(model_tag, modelfile_content)

            # 3. Warm-up probe
            probe_ok, latency_ms, probe_err = await self.warm_up_probe(
                model_tag, max_latency_ms=max_probe_latency_ms
            )

            if not probe_ok:
                logger.error("Hot-reload rejected: warm-up probe failed for '%s': %s", model_tag, probe_err)
                return HotReloadResult(
                    success=False,
                    model_tag=model_tag,
                    probe_latency_ms=latency_ms,
                    error=f"Warm-up probe failed: {probe_err}",
                    details={"modelfile_config": modelfile_config.model_dump()},
                )

            # 4. Atomic model pointer update
            if provider is not None:
                if hasattr(provider, "set_model_name"):
                    provider.set_model_name(model_tag)
                elif hasattr(provider, "_model_name"):
                    provider._model_name = model_tag

            if orchestrator is not None:
                if hasattr(orchestrator, "update_model"):
                    orchestrator.update_model(model_tag)
                elif hasattr(orchestrator, "provider") and hasattr(orchestrator.provider, "set_model_name"):
                    orchestrator.provider.set_model_name(model_tag)

            logger.info("Successfully hot-reloaded active model to '%s'", model_tag)
            return HotReloadResult(
                success=True,
                model_tag=model_tag,
                probe_latency_ms=latency_ms,
                details={"modelfile_config": modelfile_config.model_dump()},
            )

        except Exception as e:
            logger.exception("Unexpected error during hot-reload of '%s': %s", model_tag, e)
            return HotReloadResult(
                success=False,
                model_tag=model_tag,
                error=str(e),
                details={"modelfile_config": modelfile_config.model_dump()},
            )
