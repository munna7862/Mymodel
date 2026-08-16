"""Training dataset curation, provenance tracking, quality gates, QLoRA training pipeline, candidate registry, and champion promotion/rollback."""

from nova.training.adapter_registry import (
    AdapterRegistryError,
    CandidateAdapterRegistry,
    CandidateExistsError,
    CandidateMetadata,
    CandidateNotFoundError,
    CandidateStatus,
    ChampionImmutabilityError,
    SecurityViolationError,
)
from nova.training.candidate_collector import (
    CandidateCollector,
    CandidateSample,
    EligibleSource,
    ProvenanceRecord,
)
from nova.training.dataset import (
    CuratedDataset,
    DatasetCurator,
    DatasetManifest,
    DatasetSplit,
    Deduplicator,
    MixtureGovernor,
)
from nova.training.model_registry import (
    ActiveChampionPointer,
    CanaryProbeError,
    CanaryProbeResult,
    ChampionPointerError,
    ChampionStatus,
    ChampionVersion,
    ModelRegistry,
    ModelRegistryError,
    ModelRegistryManifest,
    NoPreviousChampionError,
    RegistryCorruptionError,
    RollbackEvent,
    VersionNotFoundError,
)
from nova.training.promotion import (
    InvalidScorecardError,
    PromotionDecision,
    PromotionEngine,
    PromotionPolicy,
    PromotionPolicyError,
    PromotionVerdict,
)
from nova.training.qlora import (
    CheckpointCorruptionError,
    ModelBoundaryError,
    QLoRAConfig,
    QLoRAError,
    QLoRATrainer,
    TrainingInterruptedError,
    TrainingRunManifest,
    TrainingStepTelemetry,
    VRAMBudgetExceededError,
    VRAMSnapshot,
    get_system_vram_telemetry,
)
from nova.training.quality_gate import (
    GateResult,
    QualityGate,
    QualityRejectionCode,
    QualityScoreBreakdown,
)

from nova.training.exporter import (
    ExportManifest,
    ModelExporter,
)
from nova.training.synthesis import (
    FactualAlignmentValidator,
    InstructionPairSynthesizer,
    QAPair,
    SynthesisConfig,
    SynthesisPerspective,
)
from nova.training.web_curator import (
    CuratedWebDataset,
    CuratedWebSample,
    WebCuratorConfig,
    WebDatasetCurator,
    WebDatasetManifest,
    WebSampleSource,
)
from nova.training.web_trainer import (
    WebQLoRATrainingPipeline,
    WebTrainingConfig,
    WebTrainingReport,
)

from nova.training.models import (
    CanaryProbeMetrics,
    CanarySummary,
    DPODatasetConfig,
    DPOPreferencePair,
    DPOTrainingConfig,
    DPOTrainingMetrics,
    HotReloadResult,
    ModelfileConfig,
    RollbackResult,
    RollbackTriggerCondition,
)
from nova.training.hot_reloader import (
    ModelfileGenerator,
    OllamaHotReloader,
)
from nova.training.dpo_dataset import (
    DPOPreferencePairGenerator,
    DPOSafetyScrubber,
)
from nova.training.dpo_trainer import (
    DPOTrainer,
    compute_dpo_loss,
)
from nova.training.canary_monitor import (
    CanaryProbeMonitor,
)

__all__ = [
    "EligibleSource",
    "ProvenanceRecord",
    "CandidateSample",
    "CandidateCollector",
    "QualityRejectionCode",
    "QualityScoreBreakdown",
    "GateResult",
    "QualityGate",
    "DatasetSplit",
    "Deduplicator",
    "MixtureGovernor",
    "DatasetManifest",
    "CuratedDataset",
    "DatasetCurator",
    "QLoRAError",
    "ModelBoundaryError",
    "VRAMBudgetExceededError",
    "CheckpointCorruptionError",
    "TrainingInterruptedError",
    "QLoRAConfig",
    "VRAMSnapshot",
    "TrainingStepTelemetry",
    "TrainingRunManifest",
    "QLoRATrainer",
    "get_system_vram_telemetry",
    "AdapterRegistryError",
    "ChampionImmutabilityError",
    "SecurityViolationError",
    "CandidateExistsError",
    "CandidateNotFoundError",
    "CandidateStatus",
    "CandidateMetadata",
    "CandidateAdapterRegistry",
    # Promotion & Governance
    "PromotionPolicyError",
    "InvalidScorecardError",
    "PromotionVerdict",
    "PromotionPolicy",
    "PromotionDecision",
    "PromotionEngine",
    # Versioned Registry & Rollback
    "ModelRegistryError",
    "VersionNotFoundError",
    "ChampionPointerError",
    "NoPreviousChampionError",
    "RegistryCorruptionError",
    "CanaryProbeError",
    "ChampionStatus",
    "CanaryProbeResult",
    "RollbackEvent",
    "ChampionVersion",
    "ModelRegistryManifest",
    "ActiveChampionPointer",
    "ModelRegistry",
    # Sprint 22 additions
    "SynthesisPerspective",
    "SynthesisConfig",
    "QAPair",
    "FactualAlignmentValidator",
    "InstructionPairSynthesizer",
    "WebSampleSource",
    "CuratedWebSample",
    "WebCuratorConfig",
    "WebDatasetManifest",
    "CuratedWebDataset",
    "WebDatasetCurator",
    "WebTrainingConfig",
    "WebTrainingReport",
    "WebQLoRATrainingPipeline",
    "ExportManifest",
    "ModelExporter",
    # Sprint 25 additions: DPO, Hot-Reloading & Canary Rollback
    "DPOPreferencePair",
    "DPODatasetConfig",
    "DPOTrainingConfig",
    "DPOTrainingMetrics",
    "ModelfileConfig",
    "HotReloadResult",
    "CanaryProbeMetrics",
    "CanarySummary",
    "RollbackTriggerCondition",
    "RollbackResult",
    "ModelfileGenerator",
    "OllamaHotReloader",
    "DPOSafetyScrubber",
    "DPOPreferencePairGenerator",
    "DPOTrainer",
    "compute_dpo_loss",
    "CanaryProbeMonitor",
]
