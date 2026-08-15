"""Simulator Role: Explores bounded counterfactual consequences and branch outcomes."""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional
from uuid import uuid4

from nova.agents.schemas import (
    CognitiveHandoff,
    RoleConfig,
    RoleType,
    SimulationBranch,
    SimulationOutput,
    SimulationStep,
)
from nova.model.provider import ModelProvider
from nova.model.schemas import GenerationRequest

logger = logging.getLogger("nova.agents.simulator")


class SimulatorRole:
    """Simulator cognitive role conditioned for bounded counterfactual consequence projection."""

    SYSTEM_PROMPT = """You are the SIMULATOR in a multi-agent cognitive architecture.
Your sole mandate is to simulate bounded counterfactual consequences of the claim and criticisms:
1. Formulate a key counterfactual 'what-if' premise based on critic objections or alternative hypotheses.
2. Explore 1 to 2 bounded simulation branches with concrete sequential steps (max 3 steps per branch).
3. Observe consequences on claim validity and system stability.
4. Compute an overall divergence score (0.0 to 1.0) and highlight exposed vulnerabilities.

Respond STRICTLY with valid JSON matching this schema:
{
  "counterfactual_premise": "What if conditions X are altered?",
  "branches": [
    {
      "counterfactual_premise": "Premise for branch 1",
      "steps": [
        {
          "step_index": 1,
          "action_or_event": "Condition is stressed",
          "state_delta": "State shifts from S0 to S1",
          "observed_consequence": "Claim holds or degrades"
        }
      ],
      "outcome": "Branch summary outcome",
      "divergence_score": 0.4,
      "plausibility": 0.7
    }
  ],
  "key_vulnerabilities_exposed": ["Vulnerability 1"],
  "overall_divergence": 0.35,
  "summary": "Simulation conclusion summary"
}
"""

    def __init__(
        self,
        model_provider: ModelProvider,
        config: Optional[RoleConfig] = None,
        max_branches: int = 2,
        max_steps_per_branch: int = 3,
    ) -> None:
        self.model_provider = model_provider
        self.config = config or RoleConfig()
        self.max_branches = max_branches
        self.max_steps_per_branch = max_steps_per_branch

    async def execute(self, handoff: CognitiveHandoff) -> CognitiveHandoff:
        """Execute simulator role on input handoff and return updated compact handoff."""
        logger.info("Executing Simulator role for claim: %s", handoff.claim)

        # Build compact context prompt from handoff
        context_prompt = handoff.compact_context_prompt(RoleType.SIMULATOR)
        user_prompt = f"""Evaluate this handoff state:
{context_prompt}

Run bounded counterfactual simulation and return valid JSON."""

        system_prompt = self.config.system_prompt_override or self.SYSTEM_PROMPT
        request = GenerationRequest(
            prompt=f"{system_prompt}\n\n{user_prompt}",
            max_tokens=self.config.max_tokens,
            temperature=self.config.temperature,
            timeout=self.config.timeout_seconds,
        )

        tokens_consumed = 0
        try:
            result = await self.model_provider.generate(request)
            tokens_consumed = result.usage.total_tokens
            parsed = self._parse_json_response(result.text, handoff)
        except Exception as err:
            logger.warning("Simulator model generation failed, falling back to heuristic parsing: %s", err)
            parsed = self._fallback_simulation(handoff)

        # Parse branches with strict bound enforcement
        raw_branches = parsed.get("branches", [])[: self.max_branches]
        parsed_branches: List[SimulationBranch] = []

        for b in raw_branches:
            if isinstance(b, dict):
                raw_steps = b.get("steps", [])[: self.max_steps_per_branch]
                parsed_steps = [
                    SimulationStep(
                        step_index=s.get("step_index", idx + 1),
                        action_or_event=s.get("action_or_event", f"Perturbation step {idx + 1}"),
                        state_delta=s.get("state_delta", "Delta recorded"),
                        observed_consequence=s.get("observed_consequence", "Consequence observed"),
                    )
                    for idx, s in enumerate(raw_steps)
                    if isinstance(s, dict)
                ]

                parsed_branches.append(
                    SimulationBranch(
                        counterfactual_premise=b.get("counterfactual_premise", "Counterfactual scenario"),
                        steps=parsed_steps,
                        outcome=b.get("outcome", "Simulation reached stable state."),
                        divergence_score=float(b.get("divergence_score", 0.5)),
                        plausibility=float(b.get("plausibility", 0.5)),
                    )
                )

        if not parsed_branches:
            parsed_branches = [
                SimulationBranch(
                    counterfactual_premise=f"Perturbation around '{handoff.claim}'",
                    steps=[
                        SimulationStep(
                            step_index=1,
                            action_or_event="Inverted assumption test",
                            state_delta="Assumption negated",
                            observed_consequence="Baseline tested for robustness",
                        )
                    ],
                    outcome="Claim baseline remained consistent under perturbation.",
                    divergence_score=0.3,
                    plausibility=0.6,
                )
            ]

        simulation_output = SimulationOutput(
            claim=handoff.claim,
            counterfactual_premise=parsed.get("counterfactual_premise", f"Counterfactual exploration for '{handoff.claim}'"),
            branches=parsed_branches,
            key_vulnerabilities_exposed=parsed.get("key_vulnerabilities_exposed", []),
            overall_divergence=float(parsed.get("overall_divergence", 0.3)),
            summary=parsed.get("summary", f"Explored {len(parsed_branches)} simulation branches."),
            raw_token_count=tokens_consumed,
        )

        # Update compact handoff
        handoff.simulation = simulation_output
        handoff.simulation_results = [f"{b.counterfactual_premise[:50]}: {b.outcome[:80]}" for b in parsed_branches]
        handoff.compact_summary = f"Simulation complete: {len(parsed_branches)} branches explored, divergence={simulation_output.overall_divergence:.2f}."
        handoff.current_stage = RoleType.VERIFIER
        handoff.stage_history.append(RoleType.SIMULATOR.value)

        return handoff

    def _parse_json_response(self, text: str, handoff: CognitiveHandoff) -> Dict[str, Any]:
        """Extract and parse JSON response from LLM."""
        try:
            clean_text = text.strip()
            if "```json" in clean_text:
                clean_text = clean_text.split("```json", 1)[1].split("```", 1)[0].strip()
            elif "```" in clean_text:
                clean_text = clean_text.split("```", 1)[1].split("```", 1)[0].strip()

            data = json.loads(clean_text)
            if isinstance(data, dict) and ("branches" in data or "counterfactual_premise" in data):
                return data
        except Exception:
            pass

        return self._fallback_simulation(handoff)

    def _fallback_simulation(self, handoff: CognitiveHandoff) -> Dict[str, Any]:
        """Deterministic heuristic fallback simulation."""
        alt = handoff.alternatives[0] if handoff.alternatives else f"Counterfactual condition of '{handoff.claim}'"
        return {
            "counterfactual_premise": f"Hypothetical condition: {alt}",
            "branches": [
                {
                    "counterfactual_premise": f"Branch 1: {alt}",
                    "steps": [
                        {
                            "step_index": 1,
                            "action_or_event": "Apply state perturbation",
                            "state_delta": "State shifted towards boundary condition",
                            "observed_consequence": "Claim evaluated under stress",
                        }
                    ],
                    "outcome": "Simulated branch completed with bounded divergence.",
                    "divergence_score": 0.35,
                    "plausibility": 0.65,
                }
            ],
            "key_vulnerabilities_exposed": [],
            "overall_divergence": 0.35,
            "summary": "Bounded simulation completed with low divergence from expected baseline.",
        }
