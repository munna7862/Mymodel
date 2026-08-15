"""State machine and validation logic for Knowledge Verification States."""

from datetime import datetime, timezone
from typing import List, Optional, Tuple

from nova.learning.schemas import (
    AtomicClaim,
    EvidenceReference,
    SourceType,
    VerificationState,
)


class InvalidStateTransitionError(ValueError):
    """Raised when an illegal verification state transition is attempted."""


# Grounded source types capable of elevating claims to VERIFIED
GROUNDED_SOURCE_TYPES = {
    SourceType.USER_CORRECTION,
    SourceType.LOCAL_TOOL,
    SourceType.EXTERNAL_SOURCE,
    SourceType.INTERNAL_MEMORY,
    SourceType.MULTI_AGENT_CONSENSUS,
}

# Unverified or self-generated source types (cannot verify themselves alone)
UNVERIFIED_SOURCE_TYPES = {
    SourceType.MODEL_KNOWLEDGE,
    SourceType.MODEL_OUTPUT,
    SourceType.USER_INTERACTION,
    SourceType.SIMULATION,
}


def can_transition(
    from_state: VerificationState,
    to_state: VerificationState,
    is_simulation: bool = False,
    has_grounded_evidence: bool = False,
) -> Tuple[bool, str]:
    """Evaluate whether a state transition is legally permissible under NOVA safety policies.

    Returns:
        Tuple[bool, str]: (is_allowed, rationale)
    """
    if from_state == to_state:
        return True, "No state change."

    # Simulation Quarantine: Simulation claims cannot directly transition to VERIFIED without empirical evidence
    if is_simulation or from_state == VerificationState.SIMULATION:
        if to_state == VerificationState.VERIFIED and not has_grounded_evidence:
            return (
                False,
                "Simulation quarantine violation: Simulation claims cannot transition to VERIFIED without grounded non-simulation evidence.",
            )

    # Terminal / Superseded Rules
    if from_state == VerificationState.SUPERSEDED:
        if to_state not in (VerificationState.SUPERSEDED, VerificationState.UNKNOWN):
            return False, "A SUPERSEDED claim cannot transition back to active factual states."

    # Anti-Self-Verification: Direct promotion to VERIFIED requires grounded evidence
    if to_state == VerificationState.VERIFIED:
        if not has_grounded_evidence:
            return False, "Cannot transition to VERIFIED without verified grounded evidence references."

    return True, "Transition allowed."


def evaluate_claim_state(
    claim: AtomicClaim,
    additional_evidence: Optional[List[EvidenceReference]] = None,
) -> Tuple[VerificationState, str]:
    """Determine the correct VerificationState for a claim based on its provenance and evidence references.

    Guarantees that numeric confidence does not dictate truth or verified status.
    """
    all_evidence = list(claim.evidence)
    if additional_evidence:
        all_evidence.extend(additional_evidence)

    # Check for simulation status
    if claim.is_simulation or claim.provenance.is_simulation:
        # Check if grounded non-simulation evidence was supplied later
        grounded_non_sim = [
            e for e in all_evidence
            if e.source_type in GROUNDED_SOURCE_TYPES and not e.metadata.get("is_simulation", False)
        ]
        if grounded_non_sim:
            return VerificationState.VERIFIED, "Verified via empirical grounded evidence provided outside simulation."
        return VerificationState.SIMULATION, "Quarantined in SIMULATION state; synthetic artifacts cannot verify facts."

    # Check if there is explicit contradiction
    if claim.state == VerificationState.CONTRADICTED:
        return VerificationState.CONTRADICTED, "Claim is marked CONTRADICTED."

    # Check if claim was superseded
    if claim.state == VerificationState.SUPERSEDED:
        return VerificationState.SUPERSEDED, "Claim has been SUPERSEDED by newer verified memory."

    # Filter grounded evidence
    grounded_evidence = [e for e in all_evidence if e.source_type in GROUNDED_SOURCE_TYPES]

    # Grounding Check:
    # 1. Direct User Correction
    user_corrections = [e for e in grounded_evidence if e.source_type == SourceType.USER_CORRECTION]
    if user_corrections or claim.provenance.source_type == SourceType.USER_CORRECTION:
        return VerificationState.VERIFIED, "Directly verified via authoritative user correction."

    # 2. Local Tool Execution or External Source
    tool_or_ext = [
        e for e in grounded_evidence
        if e.source_type in (SourceType.LOCAL_TOOL, SourceType.EXTERNAL_SOURCE)
    ]
    if tool_or_ext or claim.provenance.source_type in (SourceType.LOCAL_TOOL, SourceType.EXTERNAL_SOURCE):
        return VerificationState.VERIFIED, "Verified via empirical tool execution or authoritative external source."

    # 3. Verified Internal Memory
    internal_mem = [e for e in grounded_evidence if e.source_type == SourceType.INTERNAL_MEMORY]
    if internal_mem or claim.provenance.source_type == SourceType.INTERNAL_MEMORY:
        return VerificationState.VERIFIED, "Corroborated by existing verified internal memory record."

    # 4. Multi-Agent Consensus with quorum
    consensus_ev = [e for e in grounded_evidence if e.source_type == SourceType.MULTI_AGENT_CONSENSUS]
    if consensus_ev or claim.provenance.source_type == SourceType.MULTI_AGENT_CONSENSUS:
        return VerificationState.VERIFIED, "Verified via multi-agent consensus validation."

    # If claim originated from user observation (direct observation without verification test)
    if claim.provenance.source_type == SourceType.USER_INTERACTION:
        return VerificationState.OBSERVED, "Extracted from user interaction utterance as an empirical observation."

    # Model self-generated knowledge or unsupported hypothesis
    if claim.provenance.source_type in (SourceType.MODEL_KNOWLEDGE, SourceType.MODEL_OUTPUT):
        if claim.confidence >= 0.7:
            return (
                VerificationState.PROBABLE,
                "Model-generated claim classified as PROBABLE (high model confidence does not confer VERIFIED state).",
            )
        elif claim.confidence >= 0.4:
            return (
                VerificationState.HYPOTHESIS,
                "Model-generated claim classified as HYPOTHESIS pending empirical validation.",
            )
        else:
            return (
                VerificationState.UNKNOWN,
                "Low-confidence model hypothesis classified as UNKNOWN.",
            )

    return VerificationState.UNKNOWN, "Default fallback: Insufficient grounded evidence."
