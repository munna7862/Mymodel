"""Verification policy engine enforcing anti-self-verification, grounded truth, and simulation isolation."""

from typing import List, Optional, Tuple
from uuid import UUID

from nova.learning.schemas import (
    AtomicClaim,
    EvidenceReference,
    SourceType,
    VerificationRequest,
    VerificationResponse,
    VerificationState,
)
from nova.learning.state import (
    GROUNDED_SOURCE_TYPES,
    UNVERIFIED_SOURCE_TYPES,
    can_transition,
    evaluate_claim_state,
)


class VerificationPolicyEngine:
    """Evaluates claims against verification safety policies, enforcing strict evidence grounding."""

    def __init__(self, multi_agent_quorum_threshold: int = 2):
        self.multi_agent_quorum_threshold = multi_agent_quorum_threshold

    def evaluate_verification(
        self,
        claim: AtomicClaim,
        new_evidence: Optional[List[EvidenceReference]] = None,
    ) -> VerificationResponse:
        """Evaluate a claim's verification state under NOVA safety policy rules.

        Rules Enforced:
        1. Anti-Self-Verification: Model self-generated assertions cannot verify themselves on high confidence.
        2. Grounded Verification: Promotion to VERIFIED requires evidence from grounded source types.
        3. Simulation Quarantine: Simulation claims cannot directly transition to VERIFIED without empirical evidence.
        4. Decoupled Confidence: Confidence score is preserved independently from categorical state.
        """
        previous_state = claim.state
        all_evidence = list(claim.evidence)
        if new_evidence:
            all_evidence.extend(new_evidence)

        # Check simulation status
        is_sim = claim.is_simulation or claim.provenance.is_simulation
        grounded_non_sim_evidence = [
            e for e in all_evidence
            if e.source_type in GROUNDED_SOURCE_TYPES and not e.metadata.get("is_simulation", False)
        ]

        computed_state, reasoning = evaluate_claim_state(claim, new_evidence)

        # Validate legality of transition
        allowed, transition_reasoning = can_transition(
            from_state=previous_state,
            to_state=computed_state,
            is_simulation=is_sim,
            has_grounded_evidence=bool(grounded_non_sim_evidence),
        )

        final_state = computed_state if allowed else previous_state
        if not allowed:
            reasoning = f"Transition from {previous_state.value} to {computed_state.value} blocked: {transition_reasoning}"

        # Update claim state in-place
        claim.state = final_state
        if new_evidence:
            claim.evidence.extend(new_evidence)

        return VerificationResponse(
            claim_id=claim.claim_id,
            previous_state=previous_state,
            current_state=final_state,
            confidence=claim.confidence,
            verified=(final_state == VerificationState.VERIFIED),
            reasoning=reasoning,
        )

    def detect_contradiction(
        self,
        existing_claim: AtomicClaim,
        candidate_claim: AtomicClaim,
    ) -> Tuple[bool, Optional[str]]:
        """Determine if a candidate claim logically contradicts an existing claim.

        A contradiction occurs when subject and predicate match or overlap,
        but the asserted object differs significantly and cannot co-exist.
        """
        sub_match = (
            existing_claim.subject.strip().lower() == candidate_claim.subject.strip().lower()
        )
        pred_match = (
            existing_claim.predicate.strip().lower() == candidate_claim.predicate.strip().lower()
        )

        if sub_match and pred_match:
            obj1 = existing_claim.object.strip().lower()
            obj2 = candidate_claim.object.strip().lower()

            if obj1 != obj2:
                # Contradiction detected
                reason = (
                    f"Contradiction on subject '{existing_claim.subject}' and predicate '{existing_claim.predicate}': "
                    f"Existing object '{existing_claim.object}' conflicts with candidate object '{candidate_claim.object}'."
                )
                return True, reason

        return False, None
