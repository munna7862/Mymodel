"""Entity-Relation Extractor and Triplet Parser for automated knowledge extraction."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union

from pydantic import BaseModel, Field

from nova.memory.models import ExtractedTriplet

logger = logging.getLogger("nova.memory.triplet_extractor")


class CanonicalEntityNormalizer:
    """Normalizes entity surface forms, titles, acronyms, and plural variants."""

    # Common prefixes, titles, and articles to strip for canonical keys
    HONORIFICS = {"dr.", "dr", "prof.", "prof", "mr.", "mr", "mrs.", "mrs", "ms.", "ms", "sir", "lord"}
    ARTICLES = {"the", "a", "an"}

    # Common acronym mappings
    ACRONYM_MAP = {
        "ai": "Artificial Intelligence",
        "agi": "Artificial General Intelligence",
        "ml": "Machine Learning",
        "nlp": "Natural Language Processing",
        "llm": "Large Language Model",
        "kg": "Knowledge Graph",
        "db": "Database",
        "os": "Operating System",
        "api": "Application Programming Interface",
        "url": "Uniform Resource Locator",
        "uri": "Uniform Resource Identifier",
        "usa": "United States",
        "us": "United States",
        "uk": "United Kingdom",
        "eu": "European Union",
        "un": "United Nations",
    }

    @classmethod
    def normalize_entity_name(cls, name: str) -> str:
        """Clean and normalize entity name while preserving appropriate capitalization."""
        if not name or not name.strip():
            return ""

        raw = name.strip()
        # Remove surrounding quotes or brackets
        raw = re.sub(r"^[\"\'\(\[\{]+|[\"\'\)\]\}]+$", "", raw).strip()

        # Check acronym lookup
        lower = raw.lower()
        if lower in cls.ACRONYM_MAP:
            return cls.ACRONYM_MAP[lower]

        # Strip honorifics if leading word
        words = raw.split()
        if words and words[0].lower() in cls.HONORIFICS and len(words) > 1:
            words = words[1:]

        # Strip leading articles
        if words and words[0].lower() in cls.ARTICLES and len(words) > 1:
            words = words[1:]

        normalized = " ".join(words)
        return normalized if normalized else raw

    @classmethod
    def get_canonical_key(cls, name: str) -> str:
        """Generate deterministic lowercase key for deduplication."""
        norm = cls.normalize_entity_name(name)
        # Collapse whitespace and convert to lowercase
        key = " ".join(norm.lower().split())
        # Strip trailing 's' for simple plural matching if length > 3
        if key.endswith("s") and len(key) > 3 and not key.endswith("ss"):
            key = key[:-1]
        return key

    @classmethod
    def normalize_predicate(cls, predicate: str) -> str:
        """Standardize predicate relation phrases into snake_case canonical format."""
        if not predicate or not predicate.strip():
            return "related_to"

        raw = predicate.strip().lower()
        # Replace non-alphanumeric with underscore
        clean = re.sub(r"[^a-z0-9]+", "_", raw).strip("_")

        # Standard synonyms mapping
        pred_map = {
            "is": "is_a",
            "is_an": "is_a",
            "type_of": "is_a",
            "instance_of": "is_a",
            "capital": "capital_of",
            "capital_city_of": "capital_of",
            "located": "located_in",
            "based_in": "located_in",
            "part": "part_of",
            "member": "member_of",
            "member_of": "member_of",
            "created": "created_by",
            "created_by": "created_by",
            "authored": "author_of",
            "authored_by": "created_by",
            "wrote": "author_of",
            "leads_to": "causes",
            "results_in": "causes",
            "superseded_by": "superseded_by",
        }
        return pred_map.get(clean, clean or "related_to")


class TemporalValidityParser:
    """Parses temporal expressions and timestamps from text into datetime boundaries."""

    @classmethod
    def parse_temporal_window(cls, text: str) -> Tuple[Optional[datetime], Optional[datetime]]:
        """Extract valid_from and valid_until timestamps if present in text."""
        valid_from: Optional[datetime] = None
        valid_until: Optional[datetime] = None

        if not text:
            return None, None

        # Pattern: "as of YYYY" or "in YYYY" or "since YYYY"
        m_since = re.search(r"\b(?:as of|since|from|starting in|in)\s+(\d{4})\b", text, re.IGNORECASE)
        if m_since:
            year = int(m_since.group(1))
            valid_from = datetime(year, 1, 1, tzinfo=timezone.utc)

        # Pattern: "until YYYY" or "to YYYY" or "through YYYY"
        m_until = re.search(r"\b(?:until|to|through|before|ending in)\s+(\d{4})\b", text, re.IGNORECASE)
        if m_until:
            year = int(m_until.group(1))
            valid_until = datetime(year, 12, 31, 23, 59, 59, tzinfo=timezone.utc)

        # Pattern: "YYYY-YYYY" (e.g. 2020-2024)
        m_range = re.search(r"\b(\d{4})\s*[-–—]\s*(\d{4})\b", text)
        if m_range:
            y1, y2 = int(m_range.group(1)), int(m_range.group(2))
            valid_from = datetime(y1, 1, 1, tzinfo=timezone.utc)
            valid_until = datetime(y2, 12, 31, 23, 59, 59, tzinfo=timezone.utc)

        return valid_from, valid_until


class EntityRelationExtractor:
    """Extracts high-precision structured entity-relation triplets from unstructured text."""

    def __init__(
        self,
        llm_client: Optional[Callable[[str], str]] = None,
        normalizer: Optional[CanonicalEntityNormalizer] = None,
    ) -> None:
        """Initialize extractor.

        Args:
            llm_client: Optional callable taking a prompt string and returning model text output.
            normalizer: Optional entity normalizer instance.
        """
        self._llm_client = llm_client
        self._normalizer = normalizer or CanonicalEntityNormalizer()

    def _sanitize_input(self, text: str) -> str:
        """Sanitize input against prompt injection control patterns."""
        if not text:
            return ""
        # Remove null bytes, non-printable control characters, and common delimiter injection cues
        sanitized = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]", "", text)
        # Neutralize common system prompt delimiter hijacking
        sanitized = sanitized.replace("<|im_start|>", "").replace("<|im_end|>", "")
        sanitized = sanitized.replace("```json", " ").replace("```", " ")
        return sanitized.strip()

    def _clean_json_response(self, raw_output: str) -> str:
        """Clean markdown code fences, comments, and extract valid JSON payload."""
        text = raw_output.strip()
        # Strip markdown json fences
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
        text = text.strip()

        # Find first '[' or '{' and last ']' or '}'
        start_idx = -1
        end_idx = -1
        for i, char in enumerate(text):
            if char in ("[", "{"):
                start_idx = i
                break

        for i in range(len(text) - 1, -1, -1):
            if text[i] in ("]", "}"):
                end_idx = i + 1
                break

        if start_idx != -1 and end_idx != -1 and start_idx < end_idx:
            return text[start_idx:end_idx]
        return text

    def extract_from_text(
        self,
        text: str,
        source_id: Optional[str] = None,
        default_confidence: float = 1.0,
    ) -> list[ExtractedTriplet]:
        """Extract canonical triplets from unstructured text string."""
        if not text or not text.strip():
            return []

        clean_text = self._sanitize_input(text)
        if not clean_text:
            return []

        valid_from, valid_until = TemporalValidityParser.parse_temporal_window(clean_text)

        # 1. Try LLM extraction if client provided
        if self._llm_client is not None:
            try:
                prompt = (
                    "Extract all factual entity-relation-object triplets from the text below.\n"
                    "Output ONLY a valid JSON array of objects with keys: 'subject', 'predicate', 'object', 'confidence'.\n\n"
                    f"Text: {clean_text}\n\nJSON Output:"
                )
                raw_res = self._llm_client(prompt)
                json_str = self._clean_json_response(raw_res)
                parsed = json.loads(json_str)

                if isinstance(parsed, dict) and "triplets" in parsed:
                    parsed = parsed["triplets"]

                if isinstance(parsed, list):
                    triplets: list[ExtractedTriplet] = []
                    for item in parsed:
                        if isinstance(item, dict) and "subject" in item and "predicate" in item and "object" in item:
                            sub = self._normalizer.normalize_entity_name(str(item["subject"]))
                            pred = self._normalizer.normalize_predicate(str(item["predicate"]))
                            obj = self._normalizer.normalize_entity_name(str(item["object"]))
                            conf = float(item.get("confidence", default_confidence))

                            if sub and pred and obj:
                                triplets.append(
                                    ExtractedTriplet(
                                        subject=sub,
                                        predicate=pred,
                                        object=obj,
                                        confidence=min(max(conf, 0.0), 1.0),
                                        valid_from=valid_from,
                                        valid_until=valid_until,
                                        metadata={"source_id": source_id, "extractor": "llm"} if source_id else {},
                                    )
                                )
                    if triplets:
                        return triplets
            except Exception as e:
                logger.debug("LLM triplet extraction failed or returned invalid JSON: %s. Falling back to rule parser.", e)

        # 2. Rule-based & Pattern-based deterministic fallback extractor
        return self._extract_rule_based(clean_text, valid_from, valid_until, source_id, default_confidence)

    def _extract_rule_based(
        self,
        text: str,
        valid_from: Optional[datetime],
        valid_until: Optional[datetime],
        source_id: Optional[str],
        default_confidence: float,
    ) -> list[ExtractedTriplet]:
        """Deterministic rule-based pattern extractor for declarative sentences."""
        triplets: list[ExtractedTriplet] = []
        sentences = re.split(r"[.!?;\n]+", text)

        # Standard relational regex patterns
        patterns = [
            # "X is the capital of Y" / "X is capital of Y"
            (r"^(.*?)\s+is(?:\s+the)?\s+capital(?:\s+city)?\s+of\s+(.*?)$", "capital_of"),
            # "X is a/an Y" / "X is Y"
            (r"^(.*?)\s+is\s+(?:a|an|the)\s+(.*?)$", "is_a"),
            # "X was created by Y" / "X is authored by Y"
            (r"^(.*?)\s+(?:was|is)\s+(?:created|authored|developed|founded)\s+by\s+(.*?)$", "created_by"),
            # "X wrote Y" / "X developed Y"
            (r"^(.*?)\s+(?:wrote|authored|created|developed|invented)\s+(.*?)$", "author_of"),
            # "X is located in Y" / "X is in Y"
            (r"^(.*?)\s+(?:is\s+located\s+in|is\s+based\s+in|is\s+in)\s+(.*?)$", "located_in"),
            # "X causes Y" / "X leads to Y"
            (r"^(.*?)\s+(?:causes|leads\s+to|results\s+in)\s+(.*?)$", "causes"),
            # "X supersedes Y" / "X replaces Y"
            (r"^(.*?)\s+(?:supersedes|replaces|overrides)\s+(.*?)$", "supersedes"),
            # "X has part Y" / "X contains Y"
            (r"^(.*?)\s+(?:contains|has\s+part|includes)\s+(.*?)$", "contains"),
            # "X works at Y" / "X is employed by Y"
            (r"^(.*?)\s+(?:works\s+at|is\s+employed\s+by)\s+(.*?)$", "employed_by"),
        ]

        for s in sentences:
            s_clean = s.strip()
            if not s_clean or len(s_clean.split()) < 3:
                continue

            for pattern, default_pred in patterns:
                m = re.match(pattern, s_clean, re.IGNORECASE)
                if m:
                    raw_sub, raw_obj = m.group(1).strip(), m.group(2).strip()
                    # Strip trailing temporal phrases (e.g. "in 1991", "as of 2024")
                    raw_obj = re.sub(r"\s+(?:in|as of|since|from|during)\s+\d{4}(?:-\d{4})?$", "", raw_obj, flags=re.IGNORECASE).strip()
                    sub = self._normalizer.normalize_entity_name(raw_sub)
                    pred = self._normalizer.normalize_predicate(default_pred)
                    obj = self._normalizer.normalize_entity_name(raw_obj)

                    if sub and pred and obj and sub.lower() != obj.lower():
                        triplets.append(
                            ExtractedTriplet(
                                subject=sub,
                                predicate=pred,
                                object=obj,
                                confidence=default_confidence,
                                valid_from=valid_from,
                                valid_until=valid_until,
                                metadata={"source_id": source_id, "extractor": "rule_pattern"} if source_id else {},
                            )
                        )
                    break

        return triplets
