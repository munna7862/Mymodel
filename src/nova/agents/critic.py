"""Critic Role: Attacks assumptions, exposes vulnerabilities, and synthesizes counterexamples."""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

from nova.agents.schemas import (
    AssumptionAttack,
    CognitiveHandoff,
    CriticOutput,
    RoleConfig,
    RoleType,
)
from nova.model.provider import ModelProvider
from nova.model.schemas import GenerationRequest

logger = logging.getLogger("nova.agents.critic")


class CriticRole:
    """Critic cognitive role conditioned for adversarial scrutiny and dialectical challenge."""

    SYSTEM_PROMPT = """You are the CRITIC in a multi-agent cognitive architecture.
Your sole mandate is to rigorously challenge the given claim and research findings:
1. Identify hidden, unstated, or fragile assumptions.
2. Formulate concrete counterexamples, edge cases, and failure modes.
3. Propose plausible alternative explanations/hypotheses.
4. Assign an objective vulnerability score from 0.0 (fully robust) to 1.0 (critically flawed).
5. Determine whether the claim is fundamentally robust (true/false).

Respond STRICTLY with valid JSON matching this schema:
{
  "assumptions_challenged": [
    {
      "assumption": "Assumption text",
      "counterexample": "Counterexample scenario",
      "severity": 0.6,
      "reasoning": "Why this assumption is vulnerable"
    }
  ],
  "counterexamples": ["Counterexample 1", "Counterexample 2"],
  "vulnerability_score": 0.4,
  "critic_notes": ["Key critique note 1", "Key critique note 2"],
  "alternative_hypotheses": ["Alternative explanation 1"],
  "is_robust": true
}
"""

    def __init__(
        self,
        model_provider: ModelProvider,
        config: Optional[RoleConfig] = None,
    ) -> None:
        self.model_provider = model_provider
        self.config = config or RoleConfig()

    async def execute(self, handoff: CognitiveHandoff) -> CognitiveHandoff:
        """Execute critic role on input handoff and return updated compact handoff."""
        logger.info("Executing Critic role for claim: %s", handoff.claim)

        # Build compact context prompt from handoff
        context_prompt = handoff.compact_context_prompt(RoleType.CRITIC)
        user_prompt = f"""Evaluate this handoff state:
{context_prompt}

Subject this claim and research to adversarial scrutiny and return valid JSON."""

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
            logger.warning("Critic model generation failed, falling back to heuristic parsing: %s", err)
            parsed = self._fallback_critique(handoff)

        # Parse assumption attacks
        attacks = []
        for raw_attack in parsed.get("assumptions_challenged", []):
            if isinstance(raw_attack, dict):
                attacks.append(
                    AssumptionAttack(
                        assumption=raw_attack.get("assumption", "Implicit domain regularity"),
                        counterexample=raw_attack.get("counterexample"),
                        severity=float(raw_attack.get("severity", 0.5)),
                        reasoning=raw_attack.get("reasoning", "Assumes ideal operating conditions."),
                    )
                )

        vulnerability = float(parsed.get("vulnerability_score", 0.3))
        is_robust = parsed.get("is_robust", vulnerability < 0.5)

        critic_output = CriticOutput(
            claim=handoff.claim,
            assumptions_challenged=attacks,
            counterexamples=parsed.get("counterexamples", []),
            vulnerability_score=vulnerability,
            critic_notes=parsed.get("critic_notes", [f"Evaluated claim with vulnerability score {vulnerability:.2f}"]),
            alternative_hypotheses=parsed.get("alternative_hypotheses", []),
            is_robust=is_robust,
            raw_token_count=tokens_consumed,
        )

        # Update compact handoff
        handoff.critic = critic_output
        handoff.critic_notes = critic_output.critic_notes
        handoff.alternatives = critic_output.alternative_hypotheses
        
        # Penalize confidence proportional to vulnerability score
        adjusted_conf = handoff.confidence * (1.0 - (vulnerability * 0.5))
        handoff.confidence = min(max(adjusted_conf, 0.05), 0.95)
        
        handoff.compact_summary = f"Critique complete: vulnerability={vulnerability:.2f}, {len(critic_output.counterexamples)} counterexamples."
        handoff.current_stage = RoleType.SIMULATOR
        handoff.stage_history.append(RoleType.CRITIC.value)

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
            if isinstance(data, dict) and ("assumptions_challenged" in data or "vulnerability_score" in data or "critic_notes" in data):
                return data
        except Exception:
            pass

        return self._fallback_critique(handoff)

    def _fallback_critique(self, handoff: CognitiveHandoff) -> Dict[str, Any]:
        """Deterministic heuristic fallback when LLM is unavailable."""
        has_evidence = len(handoff.evidence_refs) > 0
        vulnerability = 0.2 if has_evidence else 0.65

        return {
            "assumptions_challenged": [
                {
                    "assumption": f"Assumes universality of '{handoff.claim}'",
                    "counterexample": "Boundary conditions where premise fails under stress or noise",
                    "severity": vulnerability,
                    "reasoning": "Lack of exhaustive empirical testing across all edge parameters.",
                }
            ],
            "counterexamples": ["Edge condition with unmeasured variables"] if not has_evidence else [],
            "vulnerability_score": vulnerability,
            "critic_notes": [
                f"Challenged assumptions regarding '{handoff.claim}'",
                "Flagged need for empirical boundary stress testing",
            ],
            "alternative_hypotheses": [f"Alternative interpretation of '{handoff.claim}' under modified conditions"],
            "is_robust": has_evidence,
        }
