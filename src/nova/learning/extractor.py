"""Experience and atomic claim extractor for Project NOVA."""

import re
from datetime import datetime, timezone
from typing import List, Optional
from uuid import uuid4

from nova.learning.schemas import (
    AtomicClaim,
    EvidenceReference,
    ExtractionRequest,
    ExtractionResponse,
    ProvenanceRecord,
    SourceType,
    VerificationState,
)
from nova.learning.state import evaluate_claim_state

# Common conversational patterns that do not contain durable knowledge
CONVERSATIONAL_NOISE_PATTERNS: List[re.Pattern] = [
    re.compile(r"^\s*(hello|hi|hey|greetings|howdy|sup)(\s+(there|everyone|folks|friend|all))?\b[!.?]*\s*$", re.IGNORECASE),
    re.compile(r"^\s*(thank\s+you(\s+so\s+much|\s+very\s+much|\s+a\s+lot)?|thanks(\s+a\s+lot|\s+so\s+much)?|thx|much\s+appreciated|appreciate\s+it)\b[!.?]*\s*$", re.IGNORECASE),
    re.compile(r"^\s*(good\s*(morning|afternoon|evening|night|day))\b[!.?]*\s*$", re.IGNORECASE),
    re.compile(r"^\s*(ok|okay|cool|great|awesome|nice|got it|sounds good|understood|sure)\b[!.?]*\s*$", re.IGNORECASE),
    re.compile(r"^\s*(bye|goodbye|see you(\s+later)?|cya|farewell)\b[!.?]*\s*$", re.IGNORECASE),
    re.compile(r"^\s*(how are you|how's it going|what's up|how do you do)\b[?!.]*\s*$", re.IGNORECASE),
]

# Patterns for extracting Subject-Predicate-Object triples from factual statements
RELATION_PATTERNS = [
    # Pattern: X was released in / released in Y
    re.compile(
        r"^(?P<subject>[A-Za-z0-9_\-.\s]{2,80}?)\s+(?P<predicate>was released in|released in)\s+(?P<object>.+)$",
        re.IGNORECASE,
    ),
    # Pattern: X requires/uses/implements/supports/provides/contains Y
    re.compile(
        r"^(?P<subject>[A-Za-z0-9_\-.\s]{2,80}?)\s+(?P<predicate>requires|required|uses|used|implements|implemented|supports|supported|provides|provided|contains|contained)\s+(?P<object>.+)$",
        re.IGNORECASE,
    ),
    # Pattern: X is/was/are/were [a/an/the] Y
    re.compile(
        r"^(?P<subject>[A-Za-z0-9_\-.\s]{2,80}?)\s+(?P<predicate>is|was|are|were|has been|will be)\s+(?P<object>.+)$",
        re.IGNORECASE,
    ),
    # Pattern: X -> Y (Key-Value style)
    re.compile(
        r"^(?P<subject>[A-Za-z0-9_\-.\s]{2,80}?)\s*[:=]\s*(?P<object>.+)$",
        re.IGNORECASE,
    ),
]


class ExperienceExtractor:
    """Extracts atomic structured claims with mandatory provenance from interaction streams."""

    def __init__(self, default_confidence: float = 0.5):
        self.default_confidence = default_confidence

    def is_conversational_noise(self, text: str) -> bool:
        """Check if an utterance is purely transient social pleasantry with zero durable knowledge."""
        cleaned = text.strip()
        if not cleaned:
            return True
        for pattern in CONVERSATIONAL_NOISE_PATTERNS:
            if pattern.match(cleaned):
                return True
        return False

    def extract_claims(
        self,
        request: ExtractionRequest,
        evidence: Optional[List[EvidenceReference]] = None,
    ) -> ExtractionResponse:
        """Extract atomic claims from the provided text request."""
        cleaned_text = request.text.strip()
        if not cleaned_text:
            return ExtractionResponse(claims=[], total_extracted=0, filtered_count=0)

        # Filter pure conversational noise if enabled
        if request.filter_conversational_noise and self.is_conversational_noise(cleaned_text):
            return ExtractionResponse(claims=[], total_extracted=0, filtered_count=1)

        # Split text into candidate sentences / clauses safely without breaking decimal numbers (e.g. 3.12)
        raw_sentences = [
            s.strip()
            for s in re.split(r"(?<=[.?!;])\s+|\n+", cleaned_text)
            if s.strip()
        ]

        claims: List[AtomicClaim] = []
        filtered_count = 0

        # Mandatory provenance record for all claims extracted from this request
        provenance = ProvenanceRecord(
            source_type=request.source_type,
            source_id=request.source_id,
            actor=request.actor,
            raw_text=request.text,
            is_simulation=request.is_simulation,
            context_id=request.context_id,
            created_at=datetime.now(timezone.utc),
        )

        for sent in raw_sentences:
            sent_clean = sent.rstrip(".?!;")
            if request.filter_conversational_noise and self.is_conversational_noise(sent_clean):
                filtered_count += 1
                continue

            extracted = self._extract_single_sentence(sent_clean, provenance, evidence, request.is_simulation)
            if extracted:
                claims.extend(extracted)

        # Fallback: if no specific SPO pattern matched but sentence has factual length and isn't noise,
        # create a descriptive atomic claim
        if not claims and len(cleaned_text) > 5 and not (request.filter_conversational_noise and self.is_conversational_noise(cleaned_text)):
            subject = request.actor if request.actor else "statement"
            predicate = "asserts"
            obj = cleaned_text

            initial_state = VerificationState.SIMULATION if request.is_simulation else VerificationState.UNKNOWN
            fallback_claim = AtomicClaim(
                claim_id=uuid4(),
                subject=subject,
                predicate=predicate,
                object=obj,
                confidence=self.default_confidence,
                state=initial_state,
                provenance=provenance,
                evidence=evidence or [],
                is_simulation=request.is_simulation,
                created_at=datetime.now(timezone.utc),
                updated_at=datetime.now(timezone.utc),
            )
            state, _ = evaluate_claim_state(fallback_claim, evidence)
            fallback_claim.state = state
            claims.append(fallback_claim)

        return ExtractionResponse(
            claims=claims,
            total_extracted=len(claims),
            filtered_count=filtered_count,
        )

    def _extract_single_sentence(
        self,
        sentence: str,
        provenance: ProvenanceRecord,
        evidence: Optional[List[EvidenceReference]],
        is_simulation: bool,
    ) -> List[AtomicClaim]:
        """Attempt to extract SPO triples from a single sentence."""
        results: List[AtomicClaim] = []

        for pattern in RELATION_PATTERNS:
            match = pattern.match(sentence)
            if match:
                groups = match.groupdict()
                subject = groups.get("subject", "").strip()
                predicate = groups.get("predicate", "is").strip()
                obj = groups.get("object", "").strip()

                if subject and obj:
                    # Clean predicate
                    if predicate.lower() in ("was released in", "released in"):
                        predicate = "released_in"
                    elif (":" in sentence or "=" in sentence) and predicate == "is":
                        predicate = "defined_as"

                    initial_state = VerificationState.SIMULATION if is_simulation else VerificationState.UNKNOWN

                    claim = AtomicClaim(
                        claim_id=uuid4(),
                        subject=subject,
                        predicate=predicate,
                        object=obj,
                        confidence=self.default_confidence,
                        state=initial_state,
                        provenance=provenance,
                        evidence=evidence or [],
                        is_simulation=is_simulation,
                        created_at=datetime.now(timezone.utc),
                        updated_at=datetime.now(timezone.utc),
                    )
                    # Evaluate initial state according to safety policy
                    computed_state, _ = evaluate_claim_state(claim, evidence)
                    claim.state = computed_state
                    results.append(claim)
                    break

        return results
