"""Integration tests validating the closed-loop DPO fine-tuning, hot-reloading & canary rollback pipeline."""

import pytest
import httpx
from unittest.mock import AsyncMock, MagicMock
from pathlib import Path

from nova.metacognition.error_journal import ErrorCause, ErrorJournalEntry, ErrorJournalStore
from nova.training.dpo_dataset import DPOPreferencePairGenerator
from nova.training.dpo_trainer import DPOTrainer
from nova.training.hot_reloader import ModelfileGenerator, OllamaHotReloader
from nova.training.canary_monitor import CanaryProbeMonitor
from nova.training.model_registry import ModelRegistry, ChampionVersion, ChampionStatus
from nova.training.models import (
    DPODatasetConfig,
    DPOTrainingConfig,
    ModelfileConfig,
    CanaryProbeMetrics,
    RollbackTriggerCondition,
)
from nova.model.mock import MockProvider
from nova.orchestrator.runner import NovaOrchestrator


@pytest.mark.asyncio
async def test_full_dpo_and_hot_reloading_closed_loop_pipeline(tmp_path: Path):
    """Validate full end-to-end flow:
    1. Error journal records mined into DPO preference dataset.
    2. 4-bit DPO trainer produces LoRA adapter artifacts.
    3. Promoted candidate is hot-reloaded into Ollama and Orchestrator pointer updated.
    4. Canary monitor observes latency degradation and triggers automated rollback.
    5. Registry and Orchestrator cleanly restore previous stable champion.
    """
    # 1. Mine pairs from ErrorJournal
    journal = ErrorJournalStore()
    journal.add_entry(
        ErrorJournalEntry(
            context="What is asynchronous programming in Python?",
            wrong_answer="Python does not support async/await syntax.",
            corrected_answer="Python supports asynchronous programming using the asyncio library with async def and await coroutines.",
            cause=ErrorCause.FACTUAL_INCORRECTNESS,
        )
    )
    generator = DPOPreferencePairGenerator(config=DPODatasetConfig())
    pairs = generator.mine_from_error_journal(journal)
    assert len(pairs) == 1

    # 2. Train DPO LoRA adapter
    trainer_dir = tmp_path / "dpo_models"
    trainer = DPOTrainer(
        config=DPOTrainingConfig(epochs=1, output_dir=str(trainer_dir), beta=0.1),
        output_dir=trainer_dir,
    )
    metrics = trainer.train(pairs)
    assert len(metrics) == 1
    adapter_dir, adapter_cfg = trainer.export_adapter("candidate_dpo_champ_v2")
    assert (adapter_dir / "adapter_config.json").exists()

    # 3. ModelRegistry & Hot-Reload into Ollama
    registry = ModelRegistry(registry_dir=tmp_path / "registry", champion_dir=tmp_path / "champ")
    v1 = ChampionVersion(version="v1", model_id="candidate_v1_baseline", base_model_name_or_path="base-3b", overall_score=0.82, status=ChampionStatus.ACTIVE)
    registry._manifest.versions["v1"] = v1
    registry._manifest.active_champion_version = "v1"
    registry._save_manifest(registry._manifest)
    registry._update_pointer_file(registry._manifest.active_champion_version)

    # Register candidate as v2
    v2 = ChampionVersion(
        version="v2",
        model_id="candidate_dpo_champ_v2",
        base_model_name_or_path="base-3b",
        adapter_path=str(adapter_dir / "adapter_model.safetensors"),
        overall_score=0.92,
        status=ChampionStatus.ACTIVE,
        previous_champion_version="v1",
    )
    registry._manifest.versions["v1"].status = ChampionStatus.PREVIOUS
    registry._manifest.versions["v2"] = v2
    registry._manifest.active_champion_version = "v2"
    registry._save_manifest(registry._manifest)
    registry._update_pointer_file(registry._manifest.active_champion_version)

    # Hot-reload into Orchestrator
    mock_http = AsyncMock(spec=httpx.AsyncClient)
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"response": "Champion ready."}
    mock_http.post.return_value = mock_resp

    provider = MockProvider(model_name="nova-champion:v1")
    orchestrator = NovaOrchestrator(provider=provider)

    reloader = OllamaHotReloader(client=mock_http)
    hr_config = ModelfileConfig(
        base_model="base-3b",
        adapter_path=str(adapter_dir / "adapter_model.safetensors"),
    )
    hr_result = await reloader.hot_reload(
        model_tag="nova-champion:v2",
        modelfile_config=hr_config,
        orchestrator=orchestrator,
        provider=provider,
    )
    assert hr_result.success is True
    assert provider.model_name == "nova-champion:v2"

    # 4. Canary Monitoring & Simulated Latency Spike
    canary = CanaryProbeMonitor(
        model_tag="nova-champion:v2",
        baseline_latency_ms=100.0,
        latency_spike_threshold_pct=50.0,
        min_samples=3,
    )
    # Inject severe degradation (latency 250ms vs 100ms baseline)
    for _ in range(3):
        canary.record_metric(CanaryProbeMetrics(model_tag="nova-champion:v2", ttft_ms=100.0, tokens_per_sec=5.0, total_latency_ms=250.0))

    should_rb, cond, reason = canary.check_rollback_condition()
    assert should_rb is True
    assert cond == RollbackTriggerCondition.LATENCY_SPIKE

    # 5. Automated Rollback
    rollback_res = await canary.evaluate_and_rollback(
        registry=registry,
        hot_reloader=reloader,
        orchestrator=orchestrator,
        provider=provider,
    )
    assert rollback_res is not None
    assert rollback_res.success is True
    assert rollback_res.to_version == "v1"
    assert registry.get_active_champion().version == "v1"
    assert provider.model_name == "nova-champion:v1"
