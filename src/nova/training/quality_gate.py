"""Privacy scrubbing, quality scoring, provenance validation, and factuality gate for training data."""

from enum import Enum
import math
import re
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from nova.learning.research import supported_target
from nova.learning.schemas import VerificationState
from nova.training.candidate_collector import CandidateCollector, CandidateSample, EligibleSource


class QualityRejectionCode(str, Enum):
    """Categorical rejection reasons for candidates failing quality gate."""

    PROVENANCE_MISSING = "PROVENANCE_MISSING"
    SECRET_DETECTED = "SECRET_DETECTED"
    PII_DETECTED = "PII_DETECTED"
    LOW_QUALITY_SCORE = "LOW_QUALITY_SCORE"
    UNSUPPORTED_CLAIM = "UNSUPPORTED_CLAIM"
    CONTRADICTED_CLAIM = "CONTRADICTED_CLAIM"
    HIGH_CONFIDENCE_UNVERIFIED = "HIGH_CONFIDENCE_UNVERIFIED"
    EMPTY_CONTENT = "EMPTY_CONTENT"
    REPETITIVE_CONTENT = "REPETITIVE_CONTENT"


class QualityScoreBreakdown(BaseModel):
    """Detailed multi-factor quality scoring breakdown."""

    model_config = ConfigDict(extra="forbid")

    length_score: float = Field(..., ge=0.0, le=1.0, description="Score based on input/target length adequacy")
    diversity_score: float = Field(..., ge=0.0, le=1.0, description="Score based on vocabulary diversity and non-repetition")
    structure_score: float = Field(..., ge=0.0, le=1.0, description="Score based on structural formatting and cleanliness")
    epistemic_score: float = Field(..., ge=0.0, le=1.0, description="Score based on verification state and evidence strength")
    overall_score: float = Field(..., ge=0.0, le=1.0, description="Aggregate composite quality score")


class GateResult(BaseModel):
    """Evaluation result for a candidate sample processed through Quality Gate."""

    model_config = ConfigDict(extra="forbid")

    passed: bool = Field(..., description="Whether sample cleared all security, privacy, quality and factuality gates")
    sample_id: UUID = Field(..., description="ID of evaluated candidate sample")
    quality_score: float = Field(..., ge=0.0, le=1.0, description="Composite quality score")
    breakdown: QualityScoreBreakdown = Field(..., description="Scoring breakdown across dimensions")
    rejection_reasons: List[QualityRejectionCode] = Field(default_factory=list, description="List of failure codes if rejected")
    rejection_details: List[str] = Field(default_factory=list, description="Human-readable failure explanations")
    scrubbed_sample: Optional[CandidateSample] = Field(default=None, description="Sanitized candidate sample with PII/secrets redacted if passed")


class QualityGate:
    """Rigorous pre-training gate enforcing privacy, provenance, quality scoring, and factuality policies."""

    SECRET_PATTERNS = [
        ("openai_api_key", re.compile(r"sk-[A-Za-z0-9_-]{20,}")),
        ("anthropic_api_key", re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}")),
        ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
        ("github_token", re.compile(r"\bghp_[A-Za-z0-9]{36}\b|\bgithub_pat_[A-Za-z0-9_]{36,}\b")),
        ("private_key", re.compile(r"-----BEGIN (?:RSA|EC|DSA|OPENSSH|PGP) PRIVATE KEY-----")),
        ("jwt_token", re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_.-]{10,}")),
        ("bearer_token", re.compile(r"Bearer\s+[A-Za-z0-9_.-]{20,}", re.IGNORECASE)),
        ("generic_secret", re.compile(r"(?:api_key|secret_key|private_key|auth_token)\s*[:=]\s*['\"][A-Za-z0-9_-]{16,}['\"]", re.IGNORECASE)),
        ("password_literal", re.compile(r"password\s*[:=]\s*['\"][^'\"]{6,}['\"]", re.IGNORECASE)),
    ]

    # Capturing the UUID keeps it in the odd positions of split() for reassembly.
    _UUID = re.compile(r"\b([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})\b", re.IGNORECASE)
    _CARD = re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b")
    PII_PATTERNS = [
        ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b")),
        ("ssn", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ]

    def __init__(
        self,
        min_quality_score: float = 0.70,
        auto_scrub_pii: bool = True,
        strict_provenance: bool = True,
        strict_factuality: bool = True,
    ) -> None:
        self.min_quality_score = min_quality_score
        self.auto_scrub_pii = auto_scrub_pii
        self.strict_provenance = strict_provenance
        self.strict_factuality = strict_factuality

    @classmethod
    def detect_secrets(cls, text: str) -> List[Tuple[str, str]]:
        """Detect presence of sensitive credentials or keys in text."""
        findings = []
        for name, pattern in cls.SECRET_PATTERNS:
            matches = pattern.findall(text)
            for m in matches:
                findings.append((name, str(m)))
        return findings

    @classmethod
    def detect_pii(cls, text: str) -> List[Tuple[str, str]]:
        """Detect personal identifiable information in text."""
        findings = []
        for name, pattern in cls.PII_PATTERNS:
            findings.extend((name, match.group()) for match in pattern.finditer(text))
        for segment in cls._UUID.split(text)[::2]:
            findings.extend(("credit_card", match.group()) for match in cls._CARD.finditer(segment))
        return findings

    @classmethod
    def scrub_text(cls, text: str) -> str:
        """Redact secrets and PII from text."""
        scrubbed = text
        for name, pattern in cls.SECRET_PATTERNS:
            scrubbed = pattern.sub(f"[REDACTED_{name.upper()}]", scrubbed)
        for name, pattern in cls.PII_PATTERNS:
            scrubbed = pattern.sub(f"[REDACTED_{name.upper()}]", scrubbed)
        parts = cls._UUID.split(scrubbed)
        for index in range(0, len(parts), 2):
            parts[index] = cls._CARD.sub("[REDACTED_CREDIT_CARD]", parts[index])
        return "".join(parts)

    def _score_length(self, input_text: str, target_text: str) -> float:
        """Score based on length suitability."""
        if not input_text or not target_text:
            return 0.0
        in_len = len(input_text.strip())
        out_len = len(target_text.strip())

        if in_len < 3 or out_len < 3:
            return 0.2
        if in_len > 50000 or out_len > 50000:
            return 0.5

        # Normal curve peaking around 50 - 2000 chars
        score = min(1.0, (math.log10(in_len) + math.log10(out_len)) / 6.0)
        return max(0.4, min(1.0, score))

    def _score_diversity(self, text: str) -> float:
        """Score lexical diversity and check against repetitive gibberish."""
        words = re.findall(r"\b\w+\b", text.lower())
        if not words:
            return 0.0
        unique_words = set(words)
        ttr = len(unique_words) / len(words)

        # Check for repetitive single-character loops or short repetitions
        if len(words) > 10 and ttr < 0.2:
            return 0.1
        return min(1.0, ttr * 1.5)

    def _score_structure(self, input_text: str, target_text: str) -> float:
        """Score structural formatting, clean whitespace, and formatting indicators."""
        if not input_text.strip() or not target_text.strip():
            return 0.0
        
        # Check for extreme repetition of punctuation or lines
        lines = [line.strip() for line in target_text.splitlines() if line.strip()]
        if len(lines) > 5 and len(set(lines)) == 1:
            return 0.1  # Pure repetition of 1 line

        score = 0.8
        # Reward proper sentence termination or structured code/json
        if target_text.strip().endswith((".", "!", "?", "}", "]", ";", "```")):
            score += 0.2
        return min(1.0, score)

    def _score_epistemics(self, sample: CandidateSample) -> float:
        """Score verification and epistemic corroboration strength."""
        if sample.verification_state == VerificationState.VERIFIED:
            return 1.0
        elif sample.verification_state == VerificationState.OBSERVED:
            return 0.85
        elif sample.verification_state == VerificationState.PROBABLE:
            return 0.70
        elif sample.verification_state == VerificationState.SIMULATION:
            return 0.75 if sample.is_synthetic and sample.provenance.simulation_label else 0.40
        elif sample.verification_state == VerificationState.HYPOTHESIS:
            return 0.50
        elif sample.verification_state == VerificationState.CONTRADICTED:
            return 0.0
        return 0.30

    def compute_quality_score(self, sample: CandidateSample) -> QualityScoreBreakdown:
        """Compute multi-factor quality scoring breakdown."""
        combined_text = f"{sample.input_text} {sample.target_text}"
        length_score = self._score_length(sample.input_text, sample.target_text)
        diversity_score = self._score_diversity(combined_text)
        structure_score = self._score_structure(sample.input_text, sample.target_text)
        epistemic_score = self._score_epistemics(sample)

        overall = (
            0.20 * length_score
            + 0.25 * diversity_score
            + 0.25 * structure_score
            + 0.30 * epistemic_score
        )

        return QualityScoreBreakdown(
            length_score=round(length_score, 4),
            diversity_score=round(diversity_score, 4),
            structure_score=round(structure_score, 4),
            epistemic_score=round(epistemic_score, 4),
            overall_score=round(overall, 4),
        )

    def evaluate(self, sample: CandidateSample) -> GateResult:
        """Evaluate a candidate sample against all quality, privacy, provenance, and factuality gates."""
        rejection_reasons: List[QualityRejectionCode] = []
        rejection_details: List[str] = []

        # 1. Content Empty Check
        if not sample.input_text.strip() or not sample.target_text.strip():
            rejection_reasons.append(QualityRejectionCode.EMPTY_CONTENT)
            rejection_details.append("Candidate has empty input or target text.")

        # 2. Strict Provenance Gate
        if self.strict_provenance:
            if not sample.provenance or not sample.provenance.source_id or not sample.provenance.lineage_hash:
                rejection_reasons.append(QualityRejectionCode.PROVENANCE_MISSING)
                rejection_details.append("Candidate sample is missing valid provenance or lineage hash.")
            elif sample.provenance.is_simulation and not sample.provenance.simulation_label:
                rejection_reasons.append(QualityRejectionCode.PROVENANCE_MISSING)
                rejection_details.append("Simulation sample lacks explicit simulation_label.")

        # 3. Privacy & Secrets Detection
        full_text = f"{sample.input_text}\n{sample.target_text}"
        secrets = self.detect_secrets(full_text)
        if secrets:
            if not self.auto_scrub_pii:
                rejection_reasons.append(QualityRejectionCode.SECRET_DETECTED)
                rejection_details.append(f"Secrets detected: {[s[0] for s in secrets]}")

        pii = self.detect_pii(full_text)
        if pii and not self.auto_scrub_pii:
            rejection_reasons.append(QualityRejectionCode.PII_DETECTED)
            rejection_details.append(f"PII detected: {[p[0] for p in pii]}")

        # 4. Factuality & Verification Policy Gate
        if EligibleSource.RESEARCH_SUMMARY in (sample.source_type, sample.provenance.source_type):
            # Redaction would disconnect the target from its evidence. Reject the entire
            # research candidate when private content could survive in a reference.
            citations = "\n".join(f"{ref.uri}\n{ref.snippet}\n{ref.metadata.get('chunk_id', '')}"
                                  for ref in sample.evidence)
            if pii or self.detect_pii(citations):
                rejection_reasons.append(QualityRejectionCode.PII_DETECTED)
                rejection_details.append("Research contains personal data.")
            if secrets or self.detect_secrets(citations) or "<|" in full_text:
                rejection_reasons.append(QualityRejectionCode.SECRET_DETECTED)
                rejection_details.append("Research contains sensitive data or control tokens.")
            lineage = CandidateCollector.research_lineage(
                sample.provenance.source_id, sample.input_text, sample.target_text,
            )
            if (sample.verification_state != VerificationState.VERIFIED or sample.is_synthetic
                    or sample.provenance.lineage_hash != lineage or sample.provenance.actor != "researcher"
                    or sample.provenance.is_simulation or sample.source_type != sample.provenance.source_type
                    or not supported_target(sample.target_text, sample.evidence)):
                rejection_reasons.append(QualityRejectionCode.UNSUPPORTED_CLAIM)
                rejection_details.append("Research requires current, independent support for the exact target.")
        elif self.strict_factuality:
            if sample.verification_state == VerificationState.CONTRADICTED:
                rejection_reasons.append(QualityRejectionCode.CONTRADICTED_CLAIM)
                rejection_details.append("Candidate sample is marked CONTRADICTED by verifier.")
            elif (
                sample.confidence >= 0.85
                and sample.verification_state not in [VerificationState.VERIFIED, VerificationState.OBSERVED]
                and len(sample.evidence) == 0
            ):
                rejection_reasons.append(QualityRejectionCode.HIGH_CONFIDENCE_UNVERIFIED)
                rejection_details.append(
                    f"Sample has high confidence ({sample.confidence}) but state is {sample.verification_state.value} "
                    "without corroborating evidence."
                )
            elif (
                sample.domain in ["reasoning", "research", "corrections"]
                and sample.verification_state == VerificationState.UNKNOWN
                and len(sample.evidence) == 0
            ):
                rejection_reasons.append(QualityRejectionCode.UNSUPPORTED_CLAIM)
                rejection_details.append(f"Domain '{sample.domain}' sample has UNKNOWN verification state and 0 evidence.")

        # 5. Multi-Factor Quality Scoring
        breakdown = self.compute_quality_score(sample)
        if breakdown.diversity_score < 0.15:
            rejection_reasons.append(QualityRejectionCode.REPETITIVE_CONTENT)
            rejection_details.append(f"Lexical diversity too low ({breakdown.diversity_score}).")

        if breakdown.overall_score < self.min_quality_score:
            rejection_reasons.append(QualityRejectionCode.LOW_QUALITY_SCORE)
            rejection_details.append(
                f"Overall quality score ({breakdown.overall_score}) below threshold ({self.min_quality_score})."
            )

        passed = len(rejection_reasons) == 0

        scrubbed_sample = None
        if passed:
            # Create sanitized copy with scrubbed text and recorded transformation
            scrubbed_in = self.scrub_text(sample.input_text)
            scrubbed_out = self.scrub_text(sample.target_text)
            
            transformations = list(sample.provenance.transformations)
            if scrubbed_in != sample.input_text or scrubbed_out != sample.target_text:
                transformations.append("privacy_scrubbed")

            new_provenance = sample.provenance.model_copy(
                update={"transformations": transformations}
            )

            scrubbed_sample = sample.model_copy(
                update={
                    "input_text": scrubbed_in,
                    "target_text": scrubbed_out,
                    "provenance": new_provenance,
                }
            )

        return GateResult(
            passed=passed,
            sample_id=sample.sample_id,
            quality_score=breakdown.overall_score,
            breakdown=breakdown,
            rejection_reasons=rejection_reasons,
            rejection_details=rejection_details,
            scrubbed_sample=scrubbed_sample,
        )

    def evaluate_batch(self, samples: List[CandidateSample]) -> List[GateResult]:
        """Evaluate a batch of candidate samples."""
        return [self.evaluate(sample) for sample in samples]
