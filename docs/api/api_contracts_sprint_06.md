# API Contracts — Sprint 06: Contradiction Engine & Error Journal

## 1. Contradiction Detection & Conflict Resolution

### `ContradictionDetector`
```python
class ContradictionDetector:
    def compare_claims(self, existing_claim: AtomicClaim, candidate_claim: AtomicClaim) -> ContradictionResult:
        """Compares two claims for subject alignment, negation, and value incompatibility."""

    def scan_memory_conflicts(
        self, candidate_claim: AtomicClaim, memory_claims: List[AtomicClaim]
    ) -> List[ContradictionResult]:
        """Scans candidate claim against a list of existing memory claims."""
```

### `ConflictResolver`
```python
class ConflictResolver:
    def resolve_conflict(
        self, existing_claim: AtomicClaim, candidate_claim: AtomicClaim
    ) -> Tuple[AtomicClaim, AtomicClaim, ContradictionResult]:
        """Applies verification policies:
        - Grounded candidate updates existing to SUPERSEDED, preserves snapshot history.
        - Model candidate vs VERIFIED existing rejects candidate to CONTRADICTED.
        - Symmetrical unverified disputes mark both CONTRADICTED.
        """
```

### Data Contracts
```json
{
  "has_conflict": true,
  "conflict_type": "INCOMPATIBLE_VALUE",
  "existing_claim_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "candidate_claim_id": "7ca95f64-5717-4562-b3fc-2c963f66afa7",
  "explanation": "Existing claim SUPERSEDED by authoritative candidate (USER_CORRECTION). History preserved.",
  "resolution_action": "SUPERSEDE_EXISTING",
  "preserved_history": [
    {
      "snapshot_id": "9da85f64-5717-4562-b3fc-2c963f66afa8",
      "claim_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
      "subject": "PostgreSQL",
      "predicate": "default_port",
      "object": "5432",
      "state": "VERIFIED",
      "confidence": 1.0,
      "evidence_ids": [],
      "archived_at": "2026-08-15T12:00:00Z",
      "reason": "Archived due to conflict with candidate claim 7ca95f64-5717-4562-b3fc-2c963f66afa7"
    }
  ]
}
```

---

## 2. Error Journal & Prevention Rules

### `ErrorJournalStore`
```python
class ErrorJournalStore:
    def add_entry(self, entry: ErrorJournalEntry) -> ErrorJournalEntry: ...
    def get_entry(self, entry_id: UUID) -> Optional[ErrorJournalEntry]: ...
    def list_entries(
        self,
        severity: Optional[ErrorSeverity] = None,
        cause: Optional[ErrorCause] = None,
        status: Optional[ErrorResolutionStatus] = None,
        limit: int = 100
    ) -> List[ErrorJournalEntry]: ...
    def update_status(
        self,
        entry_id: UUID,
        status: ErrorResolutionStatus,
        resolution_notes: Optional[str] = None
    ) -> Optional[ErrorJournalEntry]: ...
    def search(self, query: str, limit: int = 50) -> List[ErrorJournalEntry]: ...
    def get_active_prevention_rules(self, scope: Optional[str] = None) -> List[PreventionRule]: ...
    def save_to_file(self, file_path: str) -> None: ...
    def load_from_file(self, file_path: str) -> None: ...
```

### `PreventionRuleEngine`
```python
class PreventionRuleEngine:
    @staticmethod
    def evaluate_context(context: str, rules: List[PreventionRule]) -> List[PreventionRuleMatch]:
        """Evaluates non-mutating contextual guidance against active prevention rules."""

    @staticmethod
    def test_rule_sandbox(rule: PreventionRule, test_contexts: List[str]) -> Dict[str, Any]:
        """Tests prevention rules in an isolated sandbox without state side-effects."""
```
