"""Live Canary Probe Telemetry & Automated Rollback Engine.

Continuously monitors live inference latency, TTFT, throughput, and error rates on active
champion models, automatically triggering rollbacks and hot-reloading previous champions
upon performance degradation.
"""

from __future__ import annotations

import asyncio
import datetime
import logging
import time
from collections import deque
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple, Union

import httpx

from nova.training.hot_reloader import OllamaHotReloader
from nova.training.model_registry import ModelRegistry
from nova.training.models import (
    CanaryProbeMetrics,
    CanarySummary,
    ModelfileConfig,
    RollbackResult,
    RollbackTriggerCondition,
)

logger = logging.getLogger(__name__)


class CanaryProbeMonitor:
    """Telemetry collector and anomaly evaluator managing automated champion rollbacks."""

    def __init__(
        self,
        model_tag: str,
        baseline_latency_ms: float = 100.0,
        latency_spike_threshold_pct: float = 50.0,
        error_threshold_rate: float = 0.20,
        min_samples: int = 3,
        max_history: int = 100,
        base_url: str = "http://127.0.0.1:11434",
        client: Optional[httpx.AsyncClient] = None,
        alert_callback: Optional[Callable[[Dict[str, Any]], Any]] = None,
    ) -> None:
        self.model_tag = model_tag
        self.baseline_latency_ms = max(1.0, baseline_latency_ms)
        self.latency_spike_threshold_pct = latency_spike_threshold_pct
        self.error_threshold_rate = error_threshold_rate
        self.min_samples = min_samples
        self.max_history = max_history
        self.base_url = base_url.rstrip("/")
        self.alert_callback = alert_callback

        self._history: Deque[CanaryProbeMetrics] = deque(maxlen=max_history)
        self._external_client = client is not None
        self._client: Optional[httpx.AsyncClient] = client

    def _get_client(self) -> httpx.AsyncClient:
        if self._external_client and self._client is not None:
            return self._client
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=httpx.Timeout(15.0),
            )
        return self._client

    async def close(self) -> None:
        """Close HTTP client if owned."""
        if not self._external_client and self._client is not None and not self._client.is_closed:
            await self._client.aclose()

    def record_metric(self, metric: CanaryProbeMetrics) -> None:
        """Manually record a probe metric into history."""
        self._history.append(metric)

    async def run_probe(
        self,
        model_tag: Optional[str] = None,
        prompt: str = "Diagnostic probe check. Answer in one word: ready.",
    ) -> CanaryProbeMetrics:
        """Execute a live probe against Ollama and record performance telemetry."""
        target_model = model_tag or self.model_tag
        client = self._get_client()
        start = time.perf_counter()

        try:
            payload = {
                "model": target_model,
                "prompt": prompt,
                "stream": False,
                "options": {
                    "num_predict": 16,
                    "temperature": 0.1,
                },
            }
            response = await client.post("/api/generate", json=payload)
            total_elapsed_ms = (time.perf_counter() - start) * 1000.0

            if response.status_code != 200:
                metric = CanaryProbeMetrics(
                    model_tag=target_model,
                    ttft_ms=total_elapsed_ms,
                    tokens_per_sec=0.0,
                    total_latency_ms=total_elapsed_ms,
                    error_occurred=True,
                    error_message=f"HTTP {response.status_code}: {response.text}",
                )
            else:
                data = response.json()
                eval_count = data.get("eval_count", 1)
                eval_duration_ns = data.get("eval_duration", 1)
                tokens_per_sec = (eval_count / (eval_duration_ns / 1e9)) if eval_duration_ns > 0 else 20.0
                ttft_ms = total_elapsed_ms * 0.3  # Estimated TTFT from total duration

                metric = CanaryProbeMetrics(
                    model_tag=target_model,
                    ttft_ms=round(ttft_ms, 2),
                    tokens_per_sec=round(tokens_per_sec, 2),
                    total_latency_ms=round(total_elapsed_ms, 2),
                    error_occurred=False,
                )

        except Exception as e:
            total_elapsed_ms = (time.perf_counter() - start) * 1000.0
            metric = CanaryProbeMetrics(
                model_tag=target_model,
                ttft_ms=total_elapsed_ms,
                tokens_per_sec=0.0,
                total_latency_ms=total_elapsed_ms,
                error_occurred=True,
                error_message=str(e),
            )

        self._history.append(metric)
        return metric

    def get_summary(self, model_tag: Optional[str] = None) -> CanarySummary:
        """Compute aggregated telemetry summary over rolling sample window."""
        target = model_tag or self.model_tag
        relevant = [m for m in self._history if m.model_tag == target]

        if not relevant:
            return CanarySummary(
                model_tag=target,
                total_probes=0,
                avg_ttft_ms=0.0,
                avg_tokens_per_sec=0.0,
                avg_latency_ms=0.0,
                error_rate=0.0,
                baseline_latency_ms=self.baseline_latency_ms,
                latency_spike_pct=0.0,
                status="no_data",
            )

        total_probes = len(relevant)
        errors = [m for m in relevant if m.error_occurred]
        error_rate = len(errors) / total_probes

        successful = [m for m in relevant if not m.error_occurred]
        if successful:
            avg_ttft = sum(m.ttft_ms for m in successful) / len(successful)
            avg_tps = sum(m.tokens_per_sec for m in successful) / len(successful)
            avg_lat = sum(m.total_latency_ms for m in successful) / len(successful)
        else:
            avg_ttft = sum(m.ttft_ms for m in relevant) / total_probes
            avg_tps = 0.0
            avg_lat = sum(m.total_latency_ms for m in relevant) / total_probes

        latency_spike_pct = ((avg_lat - self.baseline_latency_ms) / self.baseline_latency_ms) * 100.0

        status = "healthy"
        if error_rate >= self.error_threshold_rate or latency_spike_pct >= self.latency_spike_threshold_pct:
            status = "degraded"

        return CanarySummary(
            model_tag=target,
            total_probes=total_probes,
            avg_ttft_ms=round(avg_ttft, 2),
            avg_tokens_per_sec=round(avg_tps, 2),
            avg_latency_ms=round(avg_lat, 2),
            error_rate=round(error_rate, 4),
            baseline_latency_ms=round(self.baseline_latency_ms, 2),
            latency_spike_pct=round(latency_spike_pct, 2),
            status=status,
        )

    def check_rollback_condition(
        self,
        model_tag: Optional[str] = None,
    ) -> Tuple[bool, Optional[RollbackTriggerCondition], Optional[str]]:
        """Evaluate whether metrics violate SLOs and warrant automated rollback."""
        summary = self.get_summary(model_tag)

        if summary.total_probes < self.min_samples:
            return False, None, None

        if summary.error_rate >= self.error_threshold_rate:
            reason = f"Canary error rate {summary.error_rate:.1%} exceeded threshold {self.error_threshold_rate:.1%}"
            return True, RollbackTriggerCondition.ERROR_RATE_EXCEEDED, reason

        if summary.latency_spike_pct >= self.latency_spike_threshold_pct:
            reason = f"Canary latency spike {summary.latency_spike_pct:.1f}% exceeded threshold {self.latency_spike_threshold_pct:.1f}% (avg {summary.avg_latency_ms:.1f}ms vs baseline {summary.baseline_latency_ms:.1f}ms)"
            return True, RollbackTriggerCondition.LATENCY_SPIKE, reason

        return False, None, None

    async def evaluate_and_rollback(
        self,
        registry: ModelRegistry,
        hot_reloader: Optional[OllamaHotReloader] = None,
        orchestrator: Optional[Any] = None,
        provider: Optional[Any] = None,
    ) -> Optional[RollbackResult]:
        """Check rollback conditions and automatically execute rollback workflow if triggered."""
        should_rb, condition, reason = self.check_rollback_condition()
        if not should_rb or condition is None or reason is None:
            return None

        logger.warning("Automated rollback triggered for '%s': %s (Condition: %s)",
                       self.model_tag, reason, condition.value)

        current_champion = registry.get_active_champion()
        from_ver = current_champion.version

        # 1. Roll back in ModelRegistry
        restored = registry.rollback_champion(
            reason=reason,
            triggered_by="canary_probe_monitor",
        )
        to_ver = restored.version

        # 2. Hot-reload previous champion if hot_reloader provided
        if hot_reloader is not None:
            config = ModelfileConfig(
                base_model=restored.base_model_name_or_path,
                adapter_path=restored.adapter_path,
            )
            # Rollback tag
            rollback_tag = f"nova-champion:{to_ver}"
            await hot_reloader.hot_reload(
                model_tag=rollback_tag,
                modelfile_config=config,
                orchestrator=orchestrator,
                provider=provider,
            )

        # 3. Dispatch alert notification
        alert_payload = {
            "event": "AUTOMATED_ROLLBACK",
            "from_version": from_ver,
            "to_version": to_ver,
            "condition": condition.value,
            "reason": reason,
            "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }

        if self.alert_callback:
            res = self.alert_callback(alert_payload)
            if asyncio.iscoroutine(res):
                await res

        logger.info("Rollback completed successfully from '%s' to '%s'", from_ver, to_ver)
        return RollbackResult(
            success=True,
            from_version=from_ver,
            to_version=to_ver,
            reason=reason,
            condition=condition,
            metadata=alert_payload,
        )
