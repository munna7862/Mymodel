"""Public interface for Sequential Multi-Agent Cognitive Roles (Sprint 11)."""

from nova.agents.coordinator import SequentialCognitiveCoordinator, StageObserver
from nova.agents.critic import CriticRole
from nova.agents.researcher import (
    EvidenceProvider,
    InMemoryEvidenceProvider,
    ResearcherRole,
)
from nova.agents.schemas import (
    AssumptionAttack,
    CognitiveHandoff,
    CriticOutput,
    EvidenceItem,
    PipelineExecutionResult,
    ResearchOutput,
    RoleConfig,
    RoleExecutionTelemetry,
    RoleType,
    SequentialPipelineConfig,
    SimulationBranch,
    SimulationOutput,
    SimulationStep,
    VerificationOutput,
)
from nova.agents.simulator import SimulatorRole
from nova.agents.verifier import VerifierRole

__all__ = [
    "RoleType",
    "EvidenceItem",
    "ResearchOutput",
    "AssumptionAttack",
    "CriticOutput",
    "SimulationStep",
    "SimulationBranch",
    "SimulationOutput",
    "VerificationOutput",
    "CognitiveHandoff",
    "RoleConfig",
    "SequentialPipelineConfig",
    "RoleExecutionTelemetry",
    "PipelineExecutionResult",
    "EvidenceProvider",
    "InMemoryEvidenceProvider",
    "ResearcherRole",
    "CriticRole",
    "SimulatorRole",
    "VerifierRole",
    "SequentialCognitiveCoordinator",
    "StageObserver",
]
