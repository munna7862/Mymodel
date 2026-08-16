# feat(memory): Sprint 24 - Entity-Relation Knowledge Graph, Automated Belief Revision & Conflict Resolution

## Summary of Changes

Sprint 24 delivers an authoritative Entity-Relationship Knowledge Graph in SQLite, semantic triplet extraction with canonical normalization, an automated Truth Maintenance System (TMS) with belief revision cascades, and graph traversal / reconciliation CLI tooling for Project NOVA:

### 1. Relational SQLite Knowledge Graph Engine & NetworkX Bridge (`src/nova/memory/knowledge_graph.py`, `src/nova/memory/models.py`)
- SQLite schema tables `kg_entities` and `kg_relations` with foreign keys, checks, and multi-column indexes.
- Entity nodes and directed relation edges managing confidence scores, temporal validity windows (`valid_from`, `valid_until`), metadata, and provenance links.
- In-memory `NetworkX` MultiDiGraph bridge for $k$-hop neighborhood expansion, bi-directional shortest-path reasoning, and degree centrality.
- Vector grounding bridge with `VectorStore` for semantic fuzzy resolution of entity aliases and typos.
- Standard GraphML XML and JSON graph export/import utilities.

### 2. Entity-Relation Extractor & Triplet Parser (`src/nova/memory/triplet_extractor.py`)
- `EntityRelationExtractor`: Extracts structured triplets (`Subject` $\rightarrow$ `Predicate` $\rightarrow$ `Object`) with confidence scores from unstructured texts and research dossiers.
- `CanonicalEntityNormalizer`: Normalizes entity names, strips honorifics and articles, expands acronyms (e.g. AI $\rightarrow$ Artificial Intelligence), and canonicalizes predicate phrases.
- `TemporalValidityParser`: Parses natural language temporal boundaries into datetime validity windows.
- Resilient fallback parser and prompt injection input sanitization.

### 3. Truth Maintenance System (TMS) & Automated Belief Revision (`src/nova/memory/truth_maintenance.py`)
- `TruthMaintenanceEngine` & `ContradictionDetector`: Identifies factual contradictions on single-valued functional relations (`capital_of`, `president_of`, `current_version`) and direct negation pairs (`supports` vs `opposes`, `is_alive` vs `is_deceased`).
- Automated belief revision cascade: Newer or higher-confidence facts soft-deprecate older beliefs (`status="SUPERSEDED"`, `is_active=False`).
- Metacognitive audit trail: Logs belief revision events to `ErrorJournalStore` under `ErrorCause.OUTDATED_KNOWLEDGE`.
- Invalidation cascade re-evaluates dependent hypothesis nodes in `HypothesisQueue`.
- `reconcile_all()`: Full graph audit and automated reconciliation of dormant contradictions.

### 4. Knowledge Graph CLI Subcommands (`src/nova/cli/main.py`)
- `nova memory graph [--entity "<name>"] [--hops 2] [--format ascii|json|graphml] [--export <path>]`
- `nova memory reconcile [--dry-run] [--json]`
- `nova memory export --output <path> [--format json|graphml]`

---

## Quadruple-Review Quality Gates & Sign-Offs

- [x] **Dev Architect Technical Code Acceptance Review:** PASSED
- [x] **Security & AI Safety Officer Audit:** PASSED (0 vulnerabilities, parameterized ORM, input sanitization verified)
- [x] **SDET Architect Quality Gate Review:** PASSED (21/21 Sprint tests green, 538/538 full suite green)
- [x] **Product Owner Acceptance Review:** PASSED & RELEASE AUTHORIZED

---

## Verification Evidence
```bash
uv run pytest
538 passed, 2 warnings in 45.78s
```
