"""Nova Authoritative SQLite & Vector Hybrid Memory Engine."""

from nova.memory.backup import MemoryBackupManager
from nova.memory.consolidation import (
    BudgetFitResult,
    ContextBudgetManager,
    MemoryConsolidator,
)
from nova.memory.isolation import (
    SimulationContaminationError,
    SimulationIsolationValidator,
    SimulationRecord,
    SimulationStatus,
)
from nova.memory.migrations import configure_sqlite_pragmas, ensure_db_directory, init_db
from nova.memory.models import (
    Base,
    EmbeddingOutboxDBModel,
    EmbeddingOutboxItem,
    MemoryDBModel,
    MemoryItem,
    MemoryItemCreate,
    MemoryItemUpdate,
    MemoryStatus,
    MemoryType,
    OutboxAction,
    OutboxStatus,
)
from nova.memory.retrieval import (
    HybridRetrievalEngine,
    HybridRetrievalWeights,
    ScoredMemoryItem,
)
from nova.memory.sqlite_store import SQLiteMemoryStore
from nova.memory.thought_models import (
    ThoughtConclusion,
    ThoughtCycleConfig,
    ThoughtEvidenceRef,
    ThoughtRecord,
    ThoughtStage,
    ThoughtStepResult,
    ThoughtTerminationReason,
)
from nova.memory.vector_store import (
    CPUEmbeddingPipeline,
    VectorEntry,
    VectorSearchResult,
    VectorStore,
    rebuild_vector_index,
)

__all__ = [
    "Base",
    "BudgetFitResult",
    "CPUEmbeddingPipeline",
    "ContextBudgetManager",
    "EmbeddingOutboxDBModel",
    "EmbeddingOutboxItem",
    "HybridRetrievalEngine",
    "HybridRetrievalWeights",
    "MemoryBackupManager",
    "MemoryConsolidator",
    "MemoryDBModel",
    "MemoryItem",
    "MemoryItemCreate",
    "MemoryItemUpdate",
    "MemoryStatus",
    "MemoryType",
    "OutboxAction",
    "OutboxStatus",
    "SQLiteMemoryStore",
    "ScoredMemoryItem",
    "SimulationContaminationError",
    "SimulationIsolationValidator",
    "SimulationRecord",
    "SimulationStatus",
    "ThoughtConclusion",
    "ThoughtCycleConfig",
    "ThoughtEvidenceRef",
    "ThoughtRecord",
    "ThoughtStage",
    "ThoughtStepResult",
    "ThoughtTerminationReason",
    "VectorEntry",
    "VectorSearchResult",
    "VectorStore",
    "configure_sqlite_pragmas",
    "ensure_db_directory",
    "init_db",
    "rebuild_vector_index",
]

