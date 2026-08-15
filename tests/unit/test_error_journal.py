"""Unit and integration tests for Persistent Error Journal and Contextual Prevention Rules."""

from datetime import datetime, timezone
import json
from pathlib import Path
import pytest
from uuid import uuid4

from pydantic import ValidationError

from nova.learning.schemas import EvidenceReference, SourceType
from nova.metacognition.error_journal import (
    ErrorCause,
    ErrorJournalEntry,
    ErrorJournalStore,
    ErrorResolutionStatus,
    ErrorSeverity,
    PreventionRule,
    PreventionRuleEngine,
    PreventionRuleMatch,
)


def _make_error_entry(
    context: str = "Calculate 15% tip on $100",
    wrong_answer: str = "$10",
    corrected_answer: str = "$15",
    cause: ErrorCause = ErrorCause.REASONING_FLAW,
    severity: ErrorSeverity = ErrorSeverity.MEDIUM,
    status: ErrorResolutionStatus = ErrorResolutionStatus.UNRESOLVED,
    rule_name: str = "Tip Calculation Rule",
) -> ErrorJournalEntry:
    """Helper fixture to create valid ErrorJournalEntry instances."""
    evidence = [
        EvidenceReference(
            source_type=SourceType.USER_CORRECTION,
            snippet="15% of 100 is 15, not 10.",
        )
    ]
    rule = PreventionRule(
        name=rule_name,
        description="Verify arithmetic percentage calculations explicitly.",
        trigger_pattern=r"(tip|percentage|vat)\s+on",
        context_scope="math",
        guidance="Double check percentage multiplication formula.",
        severity=severity,
    )
    return ErrorJournalEntry(
        context=context,
        wrong_answer=wrong_answer,
        corrected_answer=corrected_answer,
        cause=cause,
        severity=severity,
        evidence=evidence,
        prevention_rule=rule,
        resolution_status=status,
    )


class TestErrorJournalStore:
    """Test suite for ErrorJournalStore lifecycle and persistence."""

    def test_tc_journ_01_create_structured_error_journal_entry(self):
        """TC-JOURN-01: Successfully create and store structured error journal entry."""
        store = ErrorJournalStore()
        entry = _make_error_entry()

        saved = store.add_entry(entry)
        assert saved.id == entry.id
        assert saved.resolution_status == ErrorResolutionStatus.UNRESOLVED
        assert saved.cause == ErrorCause.REASONING_FLAW
        assert saved.severity == ErrorSeverity.MEDIUM
        assert len(saved.evidence) == 1
        assert saved.prevention_rule is not None
        assert saved.prevention_rule.name == "Tip Calculation Rule"

        retrieved = store.get_entry(entry.id)
        assert retrieved is not None
        assert retrieved.id == entry.id

    def test_tc_journ_02_query_and_filter_entries(self):
        """TC-JOURN-02: Query entries filtered by severity, cause, and resolution status."""
        store = ErrorJournalStore()
        e1 = _make_error_entry(
            context="Task 1", severity=ErrorSeverity.HIGH, cause=ErrorCause.FACTUAL_INCORRECTNESS
        )
        e2 = _make_error_entry(
            context="Task 2", severity=ErrorSeverity.LOW, cause=ErrorCause.TOOL_EXECUTION_FAILURE
        )
        e3 = _make_error_entry(
            context="Task 3",
            severity=ErrorSeverity.HIGH,
            cause=ErrorCause.TOOL_EXECUTION_FAILURE,
            status=ErrorResolutionStatus.RESOLVED,
        )

        store.add_entry(e1)
        store.add_entry(e2)
        store.add_entry(e3)

        # Filter by severity
        high_entries = store.list_entries(severity=ErrorSeverity.HIGH)
        assert len(high_entries) == 2

        # Filter by cause
        tool_entries = store.list_entries(cause=ErrorCause.TOOL_EXECUTION_FAILURE)
        assert len(tool_entries) == 2

        # Filter by status
        resolved_entries = store.list_entries(status=ErrorResolutionStatus.RESOLVED)
        assert len(resolved_entries) == 1
        assert resolved_entries[0].id == e3.id

    def test_tc_journ_03_lifecycle_status_transition(self):
        """TC-JOURN-03: Update resolution status to RESOLVED and verify timestamps."""
        store = ErrorJournalStore()
        entry = _make_error_entry()
        store.add_entry(entry)

        assert entry.resolved_at is None

        updated = store.update_status(
            entry.id,
            status=ErrorResolutionStatus.RESOLVED,
            resolution_notes="Fixed calculation prompt template.",
        )
        assert updated is not None
        assert updated.resolution_status == ErrorResolutionStatus.RESOLVED
        assert updated.resolved_at is not None
        assert updated.resolution_notes == "Fixed calculation prompt template."

        # Non-existent ID returns None
        assert store.update_status(uuid4(), ErrorResolutionStatus.RESOLVED) is None

    def test_tc_journ_04_file_persistence_and_reload(self, tmp_path: Path):
        """TC-JOURN-04: Persist journal entries to disk and reload cleanly."""
        file_path = str(tmp_path / "error_journal.json")
        store = ErrorJournalStore(storage_path=file_path)

        entry1 = _make_error_entry(context="First error", rule_name="Rule 1")
        entry2 = _make_error_entry(context="Second error", rule_name="Rule 2")
        store.add_entry(entry1)
        store.add_entry(entry2)

        # Ensure file exists on disk
        assert Path(file_path).exists()

        # Reload into brand new store instance
        new_store = ErrorJournalStore(storage_path=file_path)
        assert len(new_store.list_entries()) == 2
        loaded_e1 = new_store.get_entry(entry1.id)
        assert loaded_e1 is not None
        assert loaded_e1.context == "First error"
        assert loaded_e1.prevention_rule.name == "Rule 1"

    def test_tc_journ_05_search_capabilities(self):
        """TC-JOURN-05: Keyword search across contexts, answers, and prevention rules."""
        store = ErrorJournalStore()
        e1 = _make_error_entry(context="Query database for user table", wrong_answer="SELECT * FORM user")
        e2 = _make_error_entry(context="Sort array of numbers in python", wrong_answer="arr.sort_desc()")
        store.add_entry(e1)
        store.add_entry(e2)

        # Search for SQL keyword
        results_sql = store.search("database")
        assert len(results_sql) == 1
        assert results_sql[0].id == e1.id

        # Search for Python keyword
        results_py = store.search("sort_desc")
        assert len(results_py) == 1
        assert results_py[0].id == e2.id

    def test_tc_journ_06_missing_mandatory_fields_validation_error(self):
        """TC-JOURN-06: Pydantic rejects incomplete or malformed error entry payloads."""
        with pytest.raises(ValidationError):
            # Missing mandatory wrong_answer and corrected_answer
            ErrorJournalEntry(
                context="Some context",
                cause=ErrorCause.REASONING_FLAW,
            )


class TestPreventionRules:
    """Test suite for contextual non-mutating PreventionRuleEngine."""

    def test_tc_prev_01_prevention_rule_evaluation_match(self):
        """TC-PREV-01: Rule triggers contextual guidance on matching context pattern."""
        rule = PreventionRule(
            name="VAT Global Assumption Rule",
            description="Prevent assuming standard 20% VAT everywhere.",
            trigger_pattern=r"calculate\s+vat",
            context_scope="financial",
            guidance="Always prompt or check user jurisdiction before applying VAT rates.",
            severity=ErrorSeverity.HIGH,
        )

        context = "Please calculate VAT for our new customer order in Germany."
        matches = PreventionRuleEngine.evaluate_context(context, [rule])

        assert len(matches) == 1
        assert matches[0].rule_name == "VAT Global Assumption Rule"
        assert matches[0].context_scope == "financial"
        assert "Always prompt" in matches[0].guidance
        assert matches[0].severity == ErrorSeverity.HIGH

    def test_tc_prev_02_inactive_or_unmatched_context(self):
        """TC-PREV-02: Inactive or non-matching rules do not produce false positive guidance."""
        rule_active = PreventionRule(
            name="SQL Injection Rule",
            description="Prevent raw string formatting in SQL.",
            trigger_pattern=r"select\s+\*\s+from",
            context_scope="sql",
            guidance="Use parameterized queries.",
        )
        rule_inactive = PreventionRule(
            name="Inactive Rule",
            description="Disabled rule.",
            trigger_pattern=r"python",
            context_scope="code",
            guidance="Some guidance",
            is_active=False,
        )

        python_context = "Refactor the python class hierarchy in auth.py"
        matches = PreventionRuleEngine.evaluate_context(python_context, [rule_active, rule_inactive])
        assert len(matches) == 0

    def test_tc_prev_03_test_rule_in_sandbox(self):
        """TC-PREV-03: Test candidate prevention rule in sandbox diagnostics without state mutations."""
        rule = PreventionRule(
            name="Division by Zero Guard",
            description="Prevent unhandled division operations.",
            trigger_pattern=r"(divide|division|\/)\s+by",
            context_scope="math",
            guidance="Guard against zero denominator.",
        )

        test_contexts = [
            "Compute 10 divide by x",
            "What is division by zero?",
            "List prime numbers up to 50",
        ]

        report = PreventionRuleEngine.test_rule_sandbox(rule, test_contexts)
        assert report["total_tested"] == 3
        assert report["total_matches"] == 2
        assert report["rule_name"] == "Division by Zero Guard"

    def test_tc_prev_04_get_active_prevention_rules_filtering(self):
        """TC-PREV-04: Retrieve active prevention rules from store with scope filtering."""
        store = ErrorJournalStore()
        e1 = _make_error_entry(rule_name="Rule Math")
        e1.prevention_rule.context_scope = "math"

        e2 = _make_error_entry(rule_name="Rule Code")
        e2.prevention_rule.context_scope = "code"

        e3 = _make_error_entry(rule_name="Rule Inactive")
        e3.prevention_rule.is_active = False

        store.add_entry(e1)
        store.add_entry(e2)
        store.add_entry(e3)

        math_rules = store.get_active_prevention_rules(scope="math")
        assert len(math_rules) == 1
        assert math_rules[0].name == "Rule Math"

        all_active = store.get_active_prevention_rules()
        assert len(all_active) == 2
