# Sprint 05: API Contracts & Data Schemas
## Experience Extraction, Provenance & Verification State

- **Phase:** Phase 3 (Learning & Verification)
- **Sprint:** Sprint 05
- **Package:** `nova.learning`
- **Specification Version:** 1.0.0

---

## 1. Domain Schemas

### 1.1 `VerificationState` (Enum)
Categorical verification states decoupled from numeric confidence $[0.0, 1.0]$:
- `OBSERVED`: Empirical observation from user or environment without verification test.
- `VERIFIED`: Formally corroborated by grounded external source, tool output, or authoritative user correction.
- `PROBABLE`: Model hypothesis with high subjective confidence but lacking external empirical proof.
- `HYPOTHESIS`: Unverified model speculation or assertion.
- `SIMULATION`: Originating from synthetic/dream simulation environment; strictly quarantined.
- `UNKNOWN`: Insufficient evidence or unclassified claim.
- `CONTRADICTED`: Explicitly in conflict with established facts.
- `SUPERSEDED`: Historical fact replaced by newer verified record.

### 1.2 `SourceType` (Enum)
Explicit source taxonomy:
- `USER_INTERACTION`: Direct statement in user chat.
- `USER_CORRECTION`: Authoritative human correction of prior output.
- `INTERNAL_MEMORY`: Corroborated by existing persistent SQLite memory.
- `MODEL_KNOWLEDGE`: Parametric weights / generated output.
- `MODEL_OUTPUT`: Dynamic response generated during reasoning.
- `LOCAL_TOOL`: Verified execution result from sandboxed local tool.
- `EXTERNAL_SOURCE`: Cryptographically / citation-backed external data.
- `MULTI_AGENT_CONSENSUS`: Peer-reviewed multi-agent agreement meeting quorum.
- `SIMULATION`: Synthetic simulation or dream environment.

### 1.3 `EvidenceReference` (Model)
```json
{
  "evidence_id": "UUID (v4)",
  "source_type": "LOCAL_TOOL",
  "snippet": "python -c 'import sys; print(sys.version)' -> 3.12.0",
  "uri": "tool://exec/python_interpreter",
  "confidence": 1.0,
  "created_at": "2026-08-15T12:00:00Z",
  "metadata": {}
}
```

### 1.4 `ProvenanceRecord` (Model)
```json
{
  "provenance_id": "UUID (v4)",
  "source_type": "USER_INTERACTION",
  "source_id": "session_20260815_01",
  "actor": "user",
  "raw_text": "Python 3.12 was released in October 2023.",
  "is_simulation": false,
  "context_id": "chat_channel_01",
  "created_at": "2026-08-15T12:00:00Z",
  "metadata": {}
}
```

### 1.5 `AtomicClaim` (Model)
```json
{
  "claim_id": "UUID (v4)",
  "subject": "Python 3.12",
  "predicate": "released_in",
  "object": "October 2023",
  "confidence": 0.95,
  "state": "OBSERVED",
  "provenance": { ... },
  "evidence": [ ... ],
  "is_simulation": false,
  "created_at": "2026-08-15T12:00:00Z",
  "updated_at": "2026-08-15T12:00:00Z",
  "metadata": {}
}
```

---

## 2. Service Interfaces

### 2.1 `ExperienceExtractor`
- `is_conversational_noise(text: str) -> bool`
- `extract_claims(request: ExtractionRequest, evidence: Optional[List[EvidenceReference]] = None) -> ExtractionResponse`

### 2.2 `VerificationPolicyEngine`
- `evaluate_verification(claim: AtomicClaim, new_evidence: Optional[List[EvidenceReference]] = None) -> VerificationResponse`
- `detect_contradiction(existing_claim: AtomicClaim, candidate_claim: AtomicClaim) -> Tuple[bool, Optional[str]]`
