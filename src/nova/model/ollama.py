"""Asynchronous Ollama Model Provider with retry, streaming, and telemetry."""

import asyncio
import json
import logging
import random
import time
from typing import Any, AsyncIterator, Dict, Optional

import httpx

from nova.model.exceptions import (
    ModelConfigurationError,
    ModelConnectionError,
    ModelProviderError,
    ModelStreamError,
    ModelTimeoutError,
)
from nova.model.provider import ModelProvider
from nova.model.schemas import (
    GenerationRequest,
    GenerationResult,
    HealthStatus,
    ModelInfo,
    TimingMetrics,
    TokenUsage,
)

logger = logging.getLogger(__name__)


class OllamaProvider(ModelProvider):
    """Production provider integrating with the local Ollama daemon via httpx."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        model_name: str = "nchapman/dolphin3.0-qwen2.5:3b",
        timeout_seconds: float = 60.0,
        max_retries: int = 3,
        initial_backoff_s: float = 0.5,
        client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._model_name = model_name
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.initial_backoff_s = initial_backoff_s
        self._external_client = client is not None
        self._client: Optional[httpx.AsyncClient] = client

    @property
    def model_name(self) -> str:
        return self._model_name

    def set_model_name(self, model_name: str) -> None:
        """Atomically update model name pointer without restarting client."""
        logger.info("Updating OllamaProvider model_name pointer from '%s' to '%s'", self._model_name, model_name)
        self._model_name = model_name

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=httpx.Timeout(self.timeout_seconds),
            )
        return self._client

    def _build_payload(self, request: GenerationRequest, stream: bool = False) -> Dict[str, Any]:
        target_model = request.model_name or self._model_name
        options: Dict[str, Any] = {
            "temperature": request.temperature,
            "top_p": request.top_p,
            **request.extra_options,
        }
        if request.max_tokens is not None:
            options["num_predict"] = request.max_tokens
        if request.stop_sequences:
            options["stop"] = request.stop_sequences

        payload: Dict[str, Any] = {
            "model": target_model,
            "prompt": request.prompt,
            "stream": stream,
            "options": options,
        }
        if request.system and not request.prompt.startswith("<|im_start|>"):
            payload["system"] = request.system

        return payload

    async def _execute_with_retry(
        self,
        method: str,
        path: str,
        json_data: Optional[Dict[str, Any]] = None,
    ) -> httpx.Response:
        client = self._get_client()
        url = f"{self.base_url}{path}"
        last_error: Optional[Exception] = None

        for attempt in range(1, self.max_retries + 1):
            try:
                response = await client.request(
                    method=method,
                    url=url,
                    json=json_data,
                    timeout=self.timeout_seconds,
                )
                if response.status_code >= 500 and attempt < self.max_retries:
                    # Retry on server error
                    backoff = min(8.0, self.initial_backoff_s * (2 ** (attempt - 1)) + random.uniform(0.0, 0.1))
                    logger.warning(
                        "Ollama returned HTTP %d on attempt %d/%d. Retrying in %.2fs...",
                        response.status_code,
                        attempt,
                        self.max_retries,
                        backoff,
                    )
                    await asyncio.sleep(backoff)
                    continue

                if response.status_code >= 400:
                    try:
                        err_body = response.json()
                        err_msg = err_body.get("error", response.text)
                    except Exception:
                        err_msg = response.text
                    if response.status_code == 404:
                        raise ModelConfigurationError(
                            f"Ollama resource or model not found: {err_msg}",
                            status_code=404,
                        )
                    raise ModelProviderError(
                        f"Ollama returned error {response.status_code}: {err_msg}",
                        status_code=response.status_code,
                    )

                return response

            except httpx.TimeoutException as exc:
                last_error = exc
                if attempt < self.max_retries:
                    backoff = min(8.0, self.initial_backoff_s * (2 ** (attempt - 1)))
                    logger.warning("Ollama timeout on attempt %d/%d. Retrying...", attempt, self.max_retries)
                    await asyncio.sleep(backoff)
                else:
                    raise ModelTimeoutError(
                        f"Ollama request to {path} timed out after {self.timeout_seconds}s.",
                        original_error=exc,
                    ) from exc

            except httpx.ConnectError as exc:
                last_error = exc
                if attempt < self.max_retries:
                    backoff = min(8.0, self.initial_backoff_s * (2 ** (attempt - 1)))
                    logger.warning("Ollama connection failed on attempt %d/%d. Retrying...", attempt, self.max_retries)
                    await asyncio.sleep(backoff)
                else:
                    raise ModelConnectionError(
                        f"Could not connect to Ollama daemon at {self.base_url}. Ensure Ollama is running.",
                        original_error=exc,
                    ) from exc

            except (ModelProviderError, ModelConfigurationError, ModelTimeoutError, ModelConnectionError):
                raise
            except Exception as exc:
                last_error = exc
                raise ModelProviderError(
                    f"Unexpected error executing Ollama request: {exc}",
                    original_error=exc,
                ) from exc

        raise ModelProviderError(
            f"Ollama request failed after {self.max_retries} attempts. Last error: {last_error}",
            original_error=last_error,
        )

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        """Generate complete response asynchronously with accurate usage and timing telemetry."""
        payload = self._build_payload(request, stream=False)
        start_wall = time.perf_counter()

        response = await self._execute_with_retry("POST", "/api/generate", json_data=payload)
        wall_duration_ms = (time.perf_counter() - start_wall) * 1000.0

        try:
            data = response.json()
        except Exception as exc:
            raise ModelStreamError("Malformed JSON returned by Ollama generate endpoint.", original_error=exc) from exc

        response_text = data.get("response", "")
        prompt_tokens = data.get("prompt_eval_count", 0)
        completion_tokens = data.get("eval_count", 0)
        total_tokens = prompt_tokens + completion_tokens

        # Ollama provides durations in nanoseconds; fall back to measured wall clock if 0
        total_nanos = data.get("total_duration", 0)
        total_duration_ms = (total_nanos / 1_000_000.0) if total_nanos > 0 else wall_duration_ms

        eval_nanos = data.get("eval_duration", 0)
        if eval_nanos > 0 and completion_tokens > 0:
            tokens_per_sec = completion_tokens / (eval_nanos / 1_000_000_000.0)
        elif total_duration_ms > 0 and completion_tokens > 0:
            tokens_per_sec = completion_tokens / (total_duration_ms / 1000.0)
        else:
            tokens_per_sec = 0.0

        load_nanos = data.get("load_duration", 0)
        prompt_eval_nanos = data.get("prompt_eval_duration", 0)
        ttft_ms = ((load_nanos + prompt_eval_nanos) / 1_000_000.0) if (load_nanos + prompt_eval_nanos) > 0 else None

        return GenerationResult(
            text=response_text,
            model_name=data.get("model", request.model_name or self._model_name),
            usage=TokenUsage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
            ),
            timing=TimingMetrics(
                time_to_first_token_ms=round(ttft_ms, 2) if ttft_ms is not None else None,
                total_duration_ms=round(total_duration_ms, 2),
                tokens_per_second=round(tokens_per_sec, 2),
            ),
            finish_reason="stop" if data.get("done", True) else "length",
            metadata={
                "created_at": data.get("created_at"),
                "context": data.get("context", []),
            },
        )

    async def stream(self, request: GenerationRequest) -> AsyncIterator[str]:
        """Stream response tokens sequentially with cancellation handling."""
        payload = self._build_payload(request, stream=True)
        client = self._get_client()
        url = f"{self.base_url}/api/generate"

        try:
            async with client.stream(
                "POST",
                url,
                json=payload,
                timeout=httpx.Timeout(self.timeout_seconds),
            ) as response:
                if response.status_code >= 400:
                    error_text = await response.aread()
                    raise ModelProviderError(
                        f"Ollama stream failed with HTTP {response.status_code}: {error_text.decode('utf-8', errors='ignore')}",
                        status_code=response.status_code,
                    )

                async for line in response.aiter_lines():
                    if not line:
                        continue
                    try:
                        chunk = json.loads(line)
                    except json.JSONDecodeError as exc:
                        logger.warning("Skipping malformed streaming delta: %s", line)
                        continue

                    if "error" in chunk:
                        raise ModelStreamError(f"Ollama stream error: {chunk['error']}")

                    token_delta = chunk.get("response", "")
                    if token_delta:
                        yield token_delta

                    if chunk.get("done", False):
                        break

        except asyncio.CancelledError:
            logger.info("Ollama streaming request was cancelled by client.")
            raise
        except httpx.TimeoutException as exc:
            raise ModelTimeoutError(
                f"Ollama stream timed out after {self.timeout_seconds}s.",
                original_error=exc,
            ) from exc
        except httpx.ConnectError as exc:
            raise ModelConnectionError(
                f"Could not connect to Ollama daemon at {self.base_url} for streaming.",
                original_error=exc,
            ) from exc
        except (ModelProviderError, ModelStreamError, ModelTimeoutError, ModelConnectionError):
            raise
        except Exception as exc:
            raise ModelStreamError(
                f"Unexpected error during Ollama stream: {exc}",
                original_error=exc,
            ) from exc

    async def health(self) -> HealthStatus:
        """Check Ollama daemon health and confirm whether target model is registered."""
        start = time.perf_counter()
        client = self._get_client()
        try:
            response = await client.get("/api/tags", timeout=5.0)
            latency_ms = (time.perf_counter() - start) * 1000.0

            if response.status_code != 200:
                return HealthStatus(
                    healthy=False,
                    provider_name="OllamaProvider",
                    model_name=self._model_name,
                    latency_ms=round(latency_ms, 2),
                    message=f"Ollama health check failed with status {response.status_code}.",
                )

            data = response.json()
            models = [m.get("name", "") for m in data.get("models", [])]
            model_present = any(self._model_name in m or m in self._model_name for m in models)

            return HealthStatus(
                healthy=True,
                provider_name="OllamaProvider",
                model_name=self._model_name,
                latency_ms=round(latency_ms, 2),
                message="Ollama operational. Target model present." if model_present else "Ollama operational. Target model not found in tags.",
            )

        except Exception as exc:
            latency_ms = (time.perf_counter() - start) * 1000.0
            return HealthStatus(
                healthy=False,
                provider_name="OllamaProvider",
                model_name=self._model_name,
                latency_ms=round(latency_ms, 2),
                message=f"Ollama daemon unreachable: {exc}",
            )

    async def model_info(self) -> ModelInfo:
        """Retrieve model metadata, architecture details, and quantization."""
        response = await self._execute_with_retry("POST", "/api/show", json_data={"name": self._model_name})
        try:
            data = response.json()
        except Exception as exc:
            raise ModelProviderError("Malformed JSON returned by Ollama show endpoint.", original_error=exc) from exc

        details = data.get("details", {})
        model_info_map = data.get("model_info", {})

        # Extract context length if available
        context_length = None
        for k, v in model_info_map.items():
            if "context_length" in k and isinstance(v, int):
                context_length = v
                break

        return ModelInfo(
            model_name=self._model_name,
            parameter_size=details.get("parameter_size"),
            quantization=details.get("quantization_level"),
            family=details.get("family"),
            context_length=context_length,
            metadata={
                "license": data.get("license"),
                "modelfile": data.get("modelfile"),
                "parameters": data.get("parameters"),
            },
        )

    async def close(self) -> None:
        """Close underlying HTTP client connections."""
        if self._client is not None and not self._client.is_closed and not self._external_client:
            await self._client.aclose()
            self._client = None
