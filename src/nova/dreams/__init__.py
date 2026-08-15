"""Project NOVA Dream Generator, Bounded Simulation, and Reflection Engine."""

from nova.dreams.consolidator import (
    CandidateExplanation,
    ConsolidatorConfig,
    DreamReflectionConsolidator,
    DreamReflectionReport,
    ReflectionPattern,
)
from nova.dreams.generator import (
    DreamGenerationConfig,
    DreamScenario,
    DreamScenarioGenerator,
    NoveltySeed,
)
from nova.dreams.simulator import (
    BoundedSimulator,
    HypothesisCandidate,
    SimulationConfig,
    SimulationResult,
    SimulationStep,
)

__all__ = [
    "BoundedSimulator",
    "CandidateExplanation",
    "ConsolidatorConfig",
    "DreamGenerationConfig",
    "DreamReflectionConsolidator",
    "DreamReflectionReport",
    "DreamScenario",
    "DreamScenarioGenerator",
    "HypothesisCandidate",
    "NoveltySeed",
    "ReflectionPattern",
    "SimulationConfig",
    "SimulationResult",
    "SimulationStep",
]
