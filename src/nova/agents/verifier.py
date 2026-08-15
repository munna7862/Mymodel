"""Verifier Role: Synthesizes evidence, reconciles dialectical perspectives, and assigns verification state."""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

from nova.agents.schemas import (
    CognitiveHandoff,
    RoleConfig,
    RoleType,
    VerificationOutput,
)
from nova.learning.schemas import VerificationState
from nova.model.provider import ModelProvider
from nova.model.schemas import GenerationRequest

logger = logging.getLogger("nova.agents.verifier")


class VerifierRole:
    """Verifier cognitive role with multi-perspective synthesis and anti-consensus firewall."""

    SYSTEM_PROMPT = """You are the VERIFIER in a multi-agent cognitive architecture.
Your sole mandate is to synthesize research evidence, critic objections, and simulation outcomes:
1. Reconcile supporting evidence against criticisms and counterexamples.
2. Determine whether the claim is genuinely verified by empirical proof or merely supported by speculative agreement.
3. Compute an objective corroboration score (0.0 to 1.0) and subjective confidence (0.0 to 1.0).
4. Assign a VerificationState from: VERIFIED, HYPOTHESIS, PROBABLE, CONTRADICTED, UNKNOWN.
   CRITICAL RULE: If there is NO direct empirical evidence reference, you MUST NOT assign VERIFIED (assign HYPOTHESIS or UNKNOWN instead).
5. Provide a rigorous synthesis summary.

Respond STRICTLY with valid JSON matching this schema:
{
  "verification_state": "VERIFIED",
  "corroboration_score": 0.85,
  "confidence": 0.9,
  "critic_rebuttals": ["Rebuttal to objection 1"],
  "simulation_findings": ["Finding from branch 1"],
  "synthesis_summary": "Holistic synthesis of claim evaluation",
  "unresolved_issues": []
}
"""

    def __init__(
        self,
        model_provider: ModelProvider,
        config: Optional[RoleConfig] = None,
        strict_anti_consensus: bool = True,
    ) -> None:
        self.model_provider = model_provider
        self.config = config or RoleConfig()
        self.strict_anti_consensus = strict_anti_consensus

    async def execute(self, handoff: CognitiveHandoff) -> CognitiveHandoff:
        """Execute verifier role on input handoff and return finalized compact handoff."""
        logger.info("Executing Verifier role for claim: %s", handoff.claim)

        # Build compact context prompt from handoff
        context_prompt = handoff.compact_context_prompt(RoleType.VERIFIER)
        user_prompt = f"""Evaluate this cumulative cognitive handoff:
{context_prompt}

Synthesize all findings, enforce epistemic standards, and return valid JSON."""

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
            logger.warning("Verifier model generation failed, falling back to heuristic evaluation: %s", err)
            parsed = self._fallback_verification(handoff)

        # Parse raw state candidate
        raw_state_str = str(parsed.get("verification_state", "UNKNOWN")).upper()
        try:
            candidate_state = VerificationState(raw_state_str)
        except ValueError:
            candidate_state = VerificationState.UNKNOWN

        corroboration_score = float(parsed.get("corroboration_score", 0.5))
        confidence = float(parsed.get("confidence", 0.5))

        # Anti-Consensus Firewall Enforcement (Story 11.1 & DoD)
        final_state, final_confidence, final_corroboration = self._enforce_anti_consensus_firewall(
            candidate_state=candidate_state,
            confidence=confidence,
            corroboration_score=corroboration_score,
            handoff=handoff,
        )

        verification_output = VerificationOutput(
            claim=handoff.claim,
            verification_state=final_state,
            corroboration_score=final_corroboration,
            confidence=final_confidence,
            evidence_refs=handoff.evidence_refs,
            critic_rebuttals=parsed.get("critic_rebuttals", []),
            simulation_findings=parsed.get("simulation_findings", handoff.simulation_results),
            synthesis_summary=parsed.get(
                "synthesis_summary",
                f"Evaluation completed with state '{final_state.value}' and confidence {final_confidence:.2f}.",
            ),
            unresolved_issues=parsed.get("unresolved_issues", []),
            raw_token_count=tokens_consumed,
        )

        # Finalize compact handoff
        handoff.verification = verification_output
        handoff.confidence = final_confidence
        handoff.compact_summary = verification_output.synthesis_summary
        handoff.current_stage = RoleType.VERIFIER
        handoff.stage_history.append(RoleType.VERIFIER.value)

        return handoff

    def _enforce_anti_consensus_firewall(
        self,
        candidate_state: VerificationState,
        confidence: float,
        corroboration_score: float,
        handoff: CognitiveHandoff,
    ) -> tuple[VerificationState, float, float]:
        """Strictly enforce that unsupported multi-agent consensus cannot become VERIFIED."""
        has_empirical_evidence = len(handoff.evidence_refs) > 0
        critic_vuln = handoff.critic.vulnerability_score if handoff.critic else 0.0
        has_critic_blocker = critic_vuln >= 0.7

        # 1. Anti-Consensus: If no empirical evidence exists, cannot be VERIFIED
        if self.strict_anti_consensus and candidate_state == VerificationState.VERIFIED and not has_empirical_evidence:
            logger.warning(
                "Anti-Consensus Firewall triggered: claim '%s' promoted to VERIFIED without empirical evidence. Downgrading to HYPOTHESIS.",
                handoff.claim,
            )
            return VerificationState.HYPOTHESIS, min(confidence, 0.50), min(corroboration_score, 0.40)

        # 2. Critical Critic Veto: Severe unrefuted counterexamples prevent VERIFIED
        if candidate_state == VerificationState.VERIFIED and has_critic_blocker:
            logger.warning(
                "Critic Veto triggered: claim '%s' has critical vulnerability (%.2f). Downgrading from VERIFIED to CONTRADICTED.",
                handoff.claim,
                critic_vuln,
            )
            return VerificationState.CONTRADICTED, min(confidence, 0.30), min(corroboration_score, 0.20)

        # 3. Legitimate verification
        if candidate_state == VerificationState.VERIFIED and has_empirical_evidence and not has_critic_blocker:
            return VerificationState.VERIFIED, max(confidence, 0.75), max(corroboration_score, 0.70)

        return candidate_state, confidence, corroboration_score

    def _parse_json_response(self, text: str, handoff: CognitiveHandoff) -> Dict[str, Any]:
        """Extract and parse JSON response from LLM."""
        try:
            clean_text = text.strip()
            if "```json" in clean_text:
                clean_text = clean_text.split("```json", 1)[1].split("```", 1)[0].strip()
            elif "```" in clean_text:
                clean_text = clean_text.split("```", 1)[1].split("```", 1)[0].strip()

            data = json.loads(clean_text)
            if isinstance(data, dict) and "verification_state" in data:
                return data
        except Exception:
            pass

        return self._fallback_verification(handoff)

    def _fallback_verification(self, handoff: CognitiveHandoff) -> Dict[str, Any]:
        """Deterministic heuristic synthesis when LLM is unavailable."""
        has_evidence = len(handoff.evidence_refs) > 0
        critic_vuln = handoff.critic.vulnerability_score if handoff.critic else 0.0

        if critic_vuln >= 0.7:
            state = VerificationState.CONTRADICTED.value
            corroboration = 0.15
            conf = 0.2
            summary = f"Claim '{handoff.claim}' is refuted due to severe critical counterexamples."
        elif has_evidence and critic_vuln <= 0.3:
            state = VerificationState.VERIFIED.value
            corroboration = 0.85
            conf = 0.88
            summary = f"Claim '{handoff.claim}' is verified with empirical evidence corroboration and robust defense."
        elif has_evidence:
            state = VerificationState.PROBABLE.value
            corroboration = 0.6
            conf = 0.65
            summary = f"Claim '{handoff.claim}' is probable with partial evidentiary support and moderate critique."
        else:
            state = VerificationState.HYPOTHESIS.value
            corroboration = 0.3
            conf = 0.4
            summary = f"Claim '{handoff.claim}' remains a hypothesis without direct empirical corroboration."

        return {
            "verification_state": state,
            "corroboration_score": corroboration,
            "confidence": conf,
            "critic_rebuttals": ["Addressed theoretical assumptions"],
            "simulation_findings": handoff.simulation_results,
            "synthesis_summary": summary,
            "unresolved_issues": [] if has_evidence else ["Requires independent external factual evidence"],
        }
