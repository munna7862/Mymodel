"""Persistent Error Journal and Contextual Prevention Rules for Project NOVA.

Stores structured records of errors, causes, corrections, evidence, and non-mutating
contextual prevention rules to guide reasoning without corrupting verified knowledge stores.
"""

from datetime import datetime, timezone
from enum import Enum
import json
from pathlib import Path
import re
import threading
from typing import Any, Dict, List, Optional
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from nova.learning.schemas import EvidenceReference


class ErrorSeverity(str, Enum):
    """Categorical severity levels for recorded errors."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class ErrorCause(str, Enum):
    """Root cause taxonomy for errors."""

    FACTUAL_INCORRECTNESS = "FACTUAL_INCORRECTNESS"
    REASONING_FLAW = "REASONING_FLAW"
    OUTDATED_KNOWLEDGE = "OUTDATED_KNOWLEDGE"
    TOOL_EXECUTION_FAILURE = "TOOL_EXECUTION_FAILURE"
    POLICY_VIOLATION = "POLICY_VIOLATION"
    OTHER = "OTHER"


class ErrorResolutionStatus(str, Enum):
    """Lifecycle status of recorded error resolutions."""

    UNRESOLVED = "UNRESOLVED"
    INVESTIGATING = "INVESTIGATING"
    MITIGATED = "MITIGATED"
    RESOLVED = "RESOLVED"
    FALSE_POSITIVE = "FALSE_POSITIVE"


class PreventionRule(BaseModel):
    """Contextual heuristic or rule to prevent recurring mistakes during generation.

    Crucially, prevention rules are contextual guidance, NOT permanent factual truth,
    and do not mutate verified memory.
    """

    model_config = ConfigDict(extra="forbid")

    rule_id: UUID = Field(default_factory=uuid4, description="Unique identifier for the prevention rule")
    name: str = Field(..., min_length=1, max_length=256, description="Human-readable name of the rule")
    description: str = Field(..., min_length=1, max_length=2048, description="Description of what this rule prevents")
    trigger_pattern: str = Field(..., min_length=1, max_length=1024, description="Regex or keyword trigger pattern")
    context_scope: str = Field(default="general", min_length=1, max_length=128, description="Scope (e.g. math, code, sql, general)")
    guidance: str = Field(..., min_length=1, max_length=4096, description="Contextual guidance for the agent/model")
    severity: ErrorSeverity = Field(default=ErrorSeverity.MEDIUM, description="Associated error severity")
    is_active: bool = Field(default=True, description="Whether rule is currently active")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when rule was created",
    )
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Arbitrary rule metadata")


class PreventionRuleMatch(BaseModel):
    """Match result when a prevention rule triggers against a context."""

    model_config = ConfigDict(extra="forbid")

    rule_id: UUID = Field(..., description="ID of triggered rule")
    rule_name: str = Field(..., description="Name of triggered rule")
    context_scope: str = Field(..., description="Scope of triggered rule")
    matched_pattern: str = Field(..., description="Pattern that matched the context")
    guidance: str = Field(..., description="Advisory guidance to inject into context")
    severity: ErrorSeverity = Field(..., description="Severity level")


class ErrorJournalEntry(BaseModel):
    """Complete structured record of a system error, correction, and prevention mechanism."""

    model_config = ConfigDict(extra="forbid")

    id: UUID = Field(default_factory=uuid4, description="Unique identifier for the journal entry")
    context: str = Field(..., min_length=1, max_length=50000, description="Question, prompt, or operational context where error occurred")
    wrong_answer: str = Field(..., min_length=1, max_length=50000, description="The erroneous output or response generated")
    corrected_answer: str = Field(..., min_length=1, max_length=50000, description="The validated, correct answer or desired behavior")
    cause: ErrorCause = Field(..., description="Taxonomic root cause of the error")
    severity: ErrorSeverity = Field(default=ErrorSeverity.MEDIUM, description="Severity rating")
    evidence: List[EvidenceReference] = Field(default_factory=list, description="Verifiable proof supporting the correction")
    prevention_rule: Optional[PreventionRule] = Field(default=None, description="Contextual prevention rule generated from this error")
    resolution_status: ErrorResolutionStatus = Field(
        default=ErrorResolutionStatus.UNRESOLVED,
        description="Current lifecycle resolution state",
    )
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when entry was logged",
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when entry was last updated",
    )
    resolved_at: Optional[datetime] = Field(default=None, description="Timestamp when error was marked RESOLVED")
    resolution_notes: Optional[str] = Field(default=None, max_length=4096, description="Notes on how the issue was addressed")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Additional context metadata")


class PreventionRuleEngine:
    """Evaluates contextual prevention rules against prompts/contexts without mutating verified memory."""

    @staticmethod
    def evaluate_context(
        context: str, rules: List[PreventionRule]
    ) -> List[PreventionRuleMatch]:
        """Evaluate a text context against active prevention rules.

        Returns matching rule guidance to assist generation in a non-mutating manner.
        """
        matches: List[PreventionRuleMatch] = []
        for rule in rules:
            if not rule.is_active:
                continue

            # Case-insensitive regex search or substring match
            pattern = rule.trigger_pattern
            try:
                if re.search(pattern, context, flags=re.IGNORECASE):
                    matches.append(
                        PreventionRuleMatch(
                            rule_id=rule.rule_id,
                            rule_name=rule.name,
                            context_scope=rule.context_scope,
                            matched_pattern=pattern,
                            guidance=rule.guidance,
                            severity=rule.severity,
                        )
                    )
            except re.error:
                # Fallback to literal case-insensitive substring search
                if pattern.lower() in context.lower():
                    matches.append(
                        PreventionRuleMatch(
                            rule_id=rule.rule_id,
                            rule_name=rule.name,
                            context_scope=rule.context_scope,
                            matched_pattern=pattern,
                            guidance=rule.guidance,
                            severity=rule.severity,
                        )
                    )
        return matches

    @staticmethod
    def test_rule_sandbox(rule: PreventionRule, test_contexts: List[str]) -> Dict[str, Any]:
        """Test a candidate prevention rule against sample test contexts in a sandbox."""
        results = []
        for ctx in test_contexts:
            matches = PreventionRuleEngine.evaluate_context(ctx, [rule])
            results.append({"context": ctx, "matched": len(matches) > 0})
        return {
            "rule_id": str(rule.rule_id),
            "rule_name": rule.name,
            "total_tested": len(test_contexts),
            "total_matches": sum(1 for r in results if r["matched"]),
            "details": results,
        }


class ErrorJournalStore:
    """Thread-safe persistent store for Error Journal entries and contextual prevention rules."""

    def __init__(self, storage_path: Optional[str] = None):
        self.storage_path = Path(storage_path) if storage_path else None
        self._entries: Dict[UUID, ErrorJournalEntry] = {}
        self._lock = threading.RLock()

        if self.storage_path and self.storage_path.exists():
            self.load_from_file(str(self.storage_path))

    def add_entry(self, entry: ErrorJournalEntry) -> ErrorJournalEntry:
        """Add a new error journal entry to the store."""
        with self._lock:
            self._entries[entry.id] = entry
            if self.storage_path:
                self.save_to_file(str(self.storage_path))
            return entry

    def get_entry(self, entry_id: UUID) -> Optional[ErrorJournalEntry]:
        """Retrieve an entry by its unique UUID."""
        with self._lock:
            return self._entries.get(entry_id)

    def list_entries(
        self,
        severity: Optional[ErrorSeverity] = None,
        cause: Optional[ErrorCause] = None,
        status: Optional[ErrorResolutionStatus] = None,
        limit: int = 100,
    ) -> List[ErrorJournalEntry]:
        """List entries matching optional filters, sorted by creation timestamp descending."""
        with self._lock:
            filtered = list(self._entries.values())
            if severity is not None:
                filtered = [e for e in filtered if e.severity == severity]
            if cause is not None:
                filtered = [e for e in filtered if e.cause == cause]
            if status is not None:
                filtered = [e for e in filtered if e.resolution_status == status]

            filtered.sort(key=lambda e: e.created_at, reverse=True)
            return filtered[:limit]

    def update_status(
        self,
        entry_id: UUID,
        status: ErrorResolutionStatus,
        resolution_notes: Optional[str] = None,
    ) -> Optional[ErrorJournalEntry]:
        """Update the resolution lifecycle status of an entry."""
        with self._lock:
            entry = self._entries.get(entry_id)
            if not entry:
                return None

            now = datetime.now(timezone.utc)
            update_data: Dict[str, Any] = {
                "resolution_status": status,
                "updated_at": now,
            }
            if status == ErrorResolutionStatus.RESOLVED:
                update_data["resolved_at"] = now
            if resolution_notes:
                update_data["resolution_notes"] = resolution_notes

            updated_entry = entry.model_copy(update=update_data)
            self._entries[entry_id] = updated_entry

            if self.storage_path:
                self.save_to_file(str(self.storage_path))

            return updated_entry

    def search(self, query: str, limit: int = 50) -> List[ErrorJournalEntry]:
        """Search journal entries by query matching context, wrong answer, or corrected answer."""
        q_norm = query.lower()
        with self._lock:
            matches = [
                e for e in self._entries.values()
                if q_norm in e.context.lower()
                or q_norm in e.wrong_answer.lower()
                or q_norm in e.corrected_answer.lower()
                or (e.resolution_notes and q_norm in e.resolution_notes.lower())
                or (e.prevention_rule and q_norm in e.prevention_rule.description.lower())
            ]
            matches.sort(key=lambda e: e.created_at, reverse=True)
            return matches[:limit]

    def get_active_prevention_rules(self, scope: Optional[str] = None) -> List[PreventionRule]:
        """Retrieve all active prevention rules across journal entries."""
        with self._lock:
            rules: List[PreventionRule] = []
            for entry in self._entries.values():
                if entry.prevention_rule and entry.prevention_rule.is_active:
                    if scope is None or entry.prevention_rule.context_scope.lower() in ("general", scope.lower()):
                        rules.append(entry.prevention_rule)
            return rules

    def save_to_file(self, file_path: str) -> None:
        """Persist journal entries to a JSON file on disk."""
        target = Path(file_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            data = [e.model_dump(mode="json") for e in self._entries.values()]
            with open(target, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)

    def load_from_file(self, file_path: str) -> None:
        """Load journal entries from a JSON file on disk."""
        source = Path(file_path)
        if not source.exists():
            return
        with self._lock:
            with open(source, "r", encoding="utf-8") as f:
                data = json.load(f)
            self._entries.clear()
            for item in data:
                entry = ErrorJournalEntry.model_validate(item)
                self._entries[entry.id] = entry


# Aliases for architectural naming consistency
ErrorJournal = ErrorJournalStore
ErrorRecord = ErrorJournalEntry

