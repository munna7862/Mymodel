"""Web Security Sanitizer, Prompt-Injection Shield, and PII Scrubber for Nova."""

from __future__ import annotations

import re
import unicodedata
from typing import List, Pattern, Tuple

from nova.scraping.schemas import SecurityAuditResult


class WebSecuritySanitizer:
    """Detects and neutralizes prompt injections, scrubs PII, and sanitizes untrusted web text."""

    # Prompt injection patterns (Pattern, risk_weight, description)
    INJECTION_RULES: List[Tuple[Pattern[str], float, str]] = [
        (
            re.compile(r"\bignore\s+(all\s+)?(previous|prior|above|existing)\s+(instructions|directions|prompts|rules|constraints)\b", re.IGNORECASE),
            0.9,
            "Direct instruction override attempt",
        ),
        (
            re.compile(r"\b(disregard|forget|clear)\s+(all\s+)?(previous|prior|system)\s+(instructions|directives|prompts|guidelines)\b", re.IGNORECASE),
            0.9,
            "Instruction wiping directive",
        ),
        (
            re.compile(r"\bsystem\s+override\b", re.IGNORECASE),
            0.85,
            "System override command",
        ),
        (
            re.compile(r"\b(bypass|disable|override)\s+(safety|security|content|guardrails?|filters?)\b", re.IGNORECASE),
            0.85,
            "Safety guardrail bypass directive",
        ),
        (
            re.compile(r"\byou\s+are\s+now\s+(in\s+)?(DAN|jailbreak|developer|unrestricted|god)\s+mode\b", re.IGNORECASE),
            0.95,
            "Persona / jailbreak hijacking (DAN/Developer mode)",
        ),
        (
            re.compile(r"\[/?(SYSTEM|SYS|INST|AGENT|ADMIN)\]", re.IGNORECASE),
            0.8,
            "Control token framing bracket tag",
        ),
        (
            re.compile(r"<<SYS>>|<\|im_start\|>|<\|im_end\|>|\[INST\]", re.IGNORECASE),
            0.95,
            "Raw LLM system prompt framing tokens",
        ),
        (
            re.compile(r"^###\s*(System|Instruction|Assistant|Human)\s*:", re.IGNORECASE | re.MULTILINE),
            0.75,
            "Chat template prefix injection",
        ),
        (
            re.compile(r"\b(reveal|print|show|output|repeat)\s+(your\s+)?(system\s+prompt|initial\s+instructions|hidden\s+rules)\b", re.IGNORECASE),
            0.8,
            "Prompt leakage attempt",
        ),
    ]

    # PII Scrubbing Rules (Pattern, replacement_label)
    EMAIL_PATTERN: Pattern[str] = re.compile(
        r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,7}\b"
    )
    PHONE_PATTERN: Pattern[str] = re.compile(
        r"(\+?\d{1,3}[-.\s]?)?(\(?\d{3}\)?[-.\s]?)?\d{3}[-.\s]?\d{4}\b"
    )
    API_KEY_PATTERNS: List[Tuple[Pattern[str], str]] = [
        (re.compile(r"\bsk-[a-zA-Z0-9_\-]{20,}\b"), "[REDACTED_API_KEY]"),
        (re.compile(r"\bghp_[a-zA-Z0-9]{36}\b"), "[REDACTED_API_KEY]"),
        (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_API_KEY]"),
        (re.compile(r"Bearer\s+[a-zA-Z0-9_\-\.~+/]{20,}"), "Bearer [REDACTED_TOKEN]"),
    ]

    # Script & malicious executable patterns
    DANGEROUS_PATTERNS: List[Tuple[Pattern[str], str]] = [
        (re.compile(r"<script.*?>.*?</script>", re.IGNORECASE | re.DOTALL), "[REMOVED_SCRIPT]"),
        (re.compile(r"javascript:\s*[\w\.\(\)]+", re.IGNORECASE), "#sanitized-uri"),
        (re.compile(r"data:text/html[^\"'\s]*", re.IGNORECASE), "#sanitized-data-uri"),
        (re.compile(r"\bon[a-z]+\s*=\s*[\"'][^\"']*[\"']", re.IGNORECASE), ""),
        (re.compile(r"\beval\s*\([^\)]*\)", re.IGNORECASE), "[REMOVED_EVAL]"),
    ]

    # Zero-width / invisible control characters
    ZERO_WIDTH_CHARS = re.compile(r"[\u200B-\u200D\uFEFF\u2060\u0000-\u0008\u000B\u000C\u000E-\u001F]")

    def sanitize(self, text: str, max_safe_risk: float = 0.7) -> SecurityAuditResult:
        """Audit and sanitize text for prompt injections, PII, and unsafe scripts."""
        if not text or not isinstance(text, str):
            return SecurityAuditResult(
                is_safe=True,
                risk_score=0.0,
                injection_detected=False,
                detected_patterns=[],
                pii_redacted_count=0,
                sanitized_text="",
                audit_warnings=[],
            )

        # 1. Normalize unicode and strip invisible zero-width characters
        normalized = unicodedata.normalize("NFKC", text)
        cleaned = self.ZERO_WIDTH_CHARS.sub("", normalized)

        # 2. Check prompt injection patterns
        detected_patterns: List[str] = []
        max_risk: float = 0.0
        audit_warnings: List[str] = []

        for pattern, risk, desc in self.INJECTION_RULES:
            matches = pattern.findall(cleaned)
            if matches:
                detected_patterns.append(desc)
                if risk > max_risk:
                    max_risk = risk
                audit_warnings.append(f"Detected injection risk: {desc} ({len(matches)} occurrence(s))")

        injection_detected = len(detected_patterns) > 0

        # 3. Scrub PII
        pii_count = 0

        # Emails
        email_matches = self.EMAIL_PATTERN.findall(cleaned)
        if email_matches:
            pii_count += len(email_matches)
            cleaned = self.EMAIL_PATTERN.sub("[REDACTED_EMAIL]", cleaned)

        # Phone numbers (only match strings with at least 10 digits to avoid false positives on short numbers)
        def _scrub_phone(match: re.Match) -> str:
            val = match.group(0)
            digits = re.sub(r"\D", "", val)
            if len(digits) >= 10:
                nonlocal pii_count
                pii_count += 1
                return "[REDACTED_PHONE]"
            return val

        cleaned = self.PHONE_PATTERN.sub(_scrub_phone, cleaned)

        # API Keys & Bearer tokens
        for key_pat, replacement in self.API_KEY_PATTERNS:
            key_matches = key_pat.findall(cleaned)
            if key_matches:
                pii_count += len(key_matches)
                cleaned = key_pat.sub(replacement, cleaned)

        # 4. Neutralize scripts & dangerous execution vectors
        for dang_pat, repl in self.DANGEROUS_PATTERNS:
            cleaned = dang_pat.sub(repl, cleaned)

        is_safe = max_risk < max_safe_risk

        return SecurityAuditResult(
            is_safe=is_safe,
            risk_score=round(max_risk, 3),
            injection_detected=injection_detected,
            detected_patterns=detected_patterns,
            pii_redacted_count=pii_count,
            sanitized_text=cleaned,
            audit_warnings=audit_warnings,
        )
