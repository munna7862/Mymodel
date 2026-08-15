"""Bounded Dream Scenario Generator combining memory concepts and novelty seeds."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Union
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from nova.memory.models import MemoryItem
from nova.model.provider import ModelProvider
from nova.model.schemas import GenerationRequest

logger = logging.getLogger("nova.dreams.generator")


class NoveltySeed(BaseModel):
    """Novelty seed providing creative divergence or counterfactual premise."""

    model_config = ConfigDict(extra="forbid")

    seed_id: str = Field(default_factory=lambda: str(uuid4()), description="Unique ID for novelty seed.")
    prompt: str = Field(..., min_length=1, max_length=1000, description="Counterfactual or exploratory prompt seed.")
    domain: Optional[str] = Field(default=None, max_length=128, description="Target conceptual domain.")
    divergence_level: float = Field(default=0.7, ge=0.0, le=1.0, description="Degree of counterfactual divergence (0.0=conservative, 1.0=wild).")
    tags: List[str] = Field(default_factory=list, description="Categorical descriptor tags.")


class DreamGenerationConfig(BaseModel):
    """Configuration and strict resource budgets for dream scenario generation."""

    model_config = ConfigDict(extra="forbid")

    max_tokens: int = Field(default=3000, ge=100, le=3000, description="Strict upper token limit for generation.")
    temperature: float = Field(default=0.85, ge=0.0, le=2.0, description="Sampling temperature for creative exploration.")
    timeout_seconds: float = Field(default=15.0, ge=0.5, le=120.0, description="Execution timeout.")
    max_parent_concepts: int = Field(default=5, ge=1, le=20, description="Maximum parent memory concepts to anchor scenario.")


class DreamScenario(BaseModel):
    """Authoritative structured dream scenario record with mandatory simulation metadata."""

    model_config = ConfigDict(extra="forbid")

    dream_id: str = Field(default_factory=lambda: str(uuid4()), description="Unique identifier for the dream scenario.")
    title: str = Field(..., min_length=1, max_length=256, description="Short descriptive title of the simulation.")
    premise: str = Field(..., min_length=1, description="Core counterfactual premise.")
    exploration_goals: List[str] = Field(default_factory=list, description="Specific questions or dynamics to explore.")
    parent_memory_refs: List[str] = Field(default_factory=list, description="Parent memory IDs providing lineage.")
    novelty_seed: str = Field(..., min_length=1, description="Novelty prompt seed used to generate scenario.")
    is_simulation: bool = Field(default=True, description="Simulation flag; must always be True.")
    status: str = Field(default="SIMULATION", description="Simulation status; must not be VERIFIED.")
    tokens_used: int = Field(default=0, ge=0, description="Total tokens consumed in generation.")
    budget_exceeded: bool = Field(default=False, description="Whether token budget limit was reached.")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Generation timestamp.",
    )
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Auxiliary simulation attributes.")

    @field_validator("is_simulation")
    @classmethod
    def validate_is_simulation(cls, v: bool) -> bool:
        if not v:
            raise ValueError("DreamScenario must have is_simulation=True.")
        return True

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        if v.upper() in ("VERIFIED", "FACT", "VERIFIED_FACT"):
            raise ValueError(f"DreamScenario cannot have status='{v}'. Dreams are simulations, not facts.")
        return v


class DreamScenarioGenerator:
    """Generates bounded counterfactual scenarios anchored in existing memories and novelty seeds."""

    def __init__(
        self,
        provider: Optional[ModelProvider] = None,
        config: Optional[DreamGenerationConfig] = None,
    ) -> None:
        """Initialize Dream Scenario Generator.

        Args:
            provider: Optional LLM model provider for scenario synthesis.
            config: Optional generation configuration and token bounds.
        """
        self.provider = provider
        self.config = config or DreamGenerationConfig()

    async def generate_scenario(
        self,
        concepts: Sequence[Union[str, MemoryItem]],
        novelty_seed: Union[str, NoveltySeed],
        parent_memory_refs: Optional[Sequence[str]] = None,
        config_override: Optional[DreamGenerationConfig] = None,
    ) -> DreamScenario:
        """Synthesize a bounded dream scenario from concepts and a novelty seed.

        Args:
            concepts: Anchor concepts, memory contents, or MemoryItem instances.
            novelty_seed: Novelty string prompt or NoveltySeed model.
            parent_memory_refs: Optional explicit list of parent memory IDs.
            config_override: Optional override for generation parameters.

        Returns:
            Structured DreamScenario record with complete simulation metadata.
        """
        active_config = config_override or self.config

        # Extract concept text and collect parent refs
        concept_texts: List[str] = []
        inferred_refs: List[str] = list(parent_memory_refs) if parent_memory_refs else []

        for c in concepts[: active_config.max_parent_concepts]:
            if isinstance(c, MemoryItem):
                concept_texts.append(c.content)
                if c.id not in inferred_refs:
                    inferred_refs.append(c.id)
            elif isinstance(c, str) and c.strip():
                concept_texts.append(c.strip())

        seed_prompt = novelty_seed.prompt if isinstance(novelty_seed, NoveltySeed) else str(novelty_seed).strip()
        if not seed_prompt:
            seed_prompt = "Explore counterfactual boundary dynamics."

        prompt = self._build_prompt(concept_texts, seed_prompt)

        tokens_consumed = 0
        budget_exceeded = False

        if self.provider is not None:
            try:
                gen_req = GenerationRequest(
                    prompt=prompt,
                    max_tokens=active_config.max_tokens,
                    temperature=active_config.temperature,
                )
                gen_res = await self.provider.generate(gen_req)
                raw_output = gen_res.text
                tokens_consumed = gen_res.usage.total_tokens if gen_res.usage else min(len(raw_output) // 4, active_config.max_tokens)
                if tokens_consumed >= active_config.max_tokens:
                    budget_exceeded = True
                parsed_title, parsed_premise, parsed_goals = self._parse_generation(raw_output, seed_prompt)
            except Exception as e:
                logger.warning("ModelProvider generation failed in DreamScenarioGenerator: %s. Falling back to deterministic synthesis.", e)
                parsed_title, parsed_premise, parsed_goals = self._deterministic_synthesis(concept_texts, seed_prompt)
                tokens_consumed = min(250, active_config.max_tokens)
        else:
            parsed_title, parsed_premise, parsed_goals = self._deterministic_synthesis(concept_texts, seed_prompt)
            tokens_consumed = min(250, active_config.max_tokens)

        # Build authoritative scenario
        dream_id = str(uuid4())
        return DreamScenario(
            dream_id=dream_id,
            title=parsed_title,
            premise=parsed_premise,
            exploration_goals=parsed_goals,
            parent_memory_refs=inferred_refs,
            novelty_seed=seed_prompt,
            is_simulation=True,
            status="SIMULATION",
            tokens_used=tokens_consumed,
            budget_exceeded=budget_exceeded,
            metadata={
                "concept_count": len(concept_texts),
                "divergence_level": novelty_seed.divergence_level if isinstance(novelty_seed, NoveltySeed) else 0.7,
            },
        )

    def _build_prompt(self, concepts: List[str], seed_prompt: str) -> str:
        """Construct structured prompt for LLM dream scenario generation."""
        concepts_block = "\n".join(f"- {c}" for c in concepts) if concepts else "- General foundational domain knowledge"
        return (
            f"You are Project NOVA's Counterfactual Dream Generator.\n"
            f"Given the following factual memory concepts:\n{concepts_block}\n\n"
            f"And the counterfactual novelty seed:\n\"{seed_prompt}\"\n\n"
            f"Generate a bounded what-if simulation scenario with:\n"
            f"1. Title (concise, max 10 words)\n"
            f"2. Premise (the counterfactual premise to simulate)\n"
            f"3. 2-3 Exploration Goals (questions or dynamics to explore)\n\n"
            f"Respond with JSON format:\n"
            f'{{"title": "...", "premise": "...", "goals": ["...", "..."]}}'
        )

    def _parse_generation(self, text: str, fallback_seed: str) -> tuple[str, str, List[str]]:
        """Extract structured title, premise, and goals from raw model output."""
        try:
            match = re.search(r"\{.*\}", text, re.DOTALL)
            if match:
                data = json.loads(match.group(0))
                title = data.get("title", f"Simulation: {fallback_seed[:40]}")
                premise = data.get("premise", text)
                goals = data.get("goals", ["Explore system dynamics under counterfactual assumptions"])
                return str(title), str(premise), [str(g) for g in goals]
        except Exception:
            pass

        title = f"Scenario: {fallback_seed[:50]}"
        premise = text.strip() if text.strip() else f"What if {fallback_seed}?"
        goals = ["Evaluate hypothetical consequences and system stability."]
        return title, premise, goals

    def _deterministic_synthesis(self, concepts: List[str], seed_prompt: str) -> tuple[str, str, List[str]]:
        """Deterministic scenario synthesis when offline or provider unavailable."""
        title = f"Simulation: {seed_prompt[:45]}..." if len(seed_prompt) > 45 else f"Simulation: {seed_prompt}"
        concepts_summary = ", ".join(concepts[:3]) if concepts else "system assumptions"
        premise = f"Suppose that {seed_prompt}. Under this condition, the established dynamics of ({concepts_summary}) are inverted or altered."
        goals = [
            f"Analyze consequences of '{seed_prompt[:40]}'",
            "Assess failure modes and emergent behaviors",
            "Extract testable hypotheses for downstream verification",
        ]
        return title, premise, goals
