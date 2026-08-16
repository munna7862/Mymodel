# Sprint 24: Pre-Development Test Cases Catalog

## Document Metadata
- **Sprint:** Sprint 24 (Entity-Relation Knowledge Graph, Automated Belief Revision & Conflict Resolution)
- **Phase:** Phase 16 (Entity-Relation Knowledge Graph & Automated Belief Revision)
- **Author:** SDET Architect
- **Status:** APPROVED & LOCKED FOR IMPLEMENTATION

---

## 1. Test Architecture & Scope

This catalog specifies the test cases, validation contracts, and quality gates for Sprint 24 deliverables:
1. `src/nova/memory/knowledge_graph.py` & `src/nova/memory/models.py`:
   - SQLite tables `kg_entities` and `kg_relations` with foreign keys, constraints, and multi-column indexes.
   - `KnowledgeGraphStore` managing entity nodes and directed relation edges with confidence scores, temporal validity timestamps (`valid_from`, `valid_until`), metadata, and provenance links.
   - NetworkX graph bridge for k-hop neighborhood queries, shortest-path reasoning, and subgraph extraction.
   - Semantic entity grounding with `CPUVectorStore` for fuzzy and embedding-based entity resolution.
2. `src/nova/memory/triplet_extractor.py`:
   - `EntityRelationExtractor` extracting structured triplets (`Subject` $\rightarrow$ `Predicate` $\rightarrow$ `Object`) from raw memory texts and web knowledge chunks.
   - `CanonicalEntityNormalizer` resolving aliases, acronyms, and plural variations to unified canonical entity identifiers.
   - Confidence scoring and temporal validity window assignment (`valid_from`, `valid_until`).
   - Resilient parsing with fallback handling for malformed or noisy model output.
3. `src/nova/memory/truth_maintenance.py`:
   - `TruthMaintenanceEngine` detecting factual contradictions between incoming triplets and stored knowledge graph relations / memory records.
   - Automated belief revision cascade marking contradicted/outdated records with `status="superseded"`.
   - Logging belief revision events and justification chains to `ErrorJournal` / revision history.
   - Excluding superseded triplets from hybrid retrieval queries.
   - Re-evaluating dependent hypothesis nodes in `HypothesisQueue`.
4. `src/nova/cli/main.py` & Graph Serialization:
   - CLI subcommands: `nova memory graph` (subgraph visualization in ASCII & JSON formats) and `nova memory reconcile` (belief conflict audit and resolution).
   - Standard GraphML and JSON graph export/import utilities.

---

## 2. Test Cases Specification

### Suite 24.1: SQLite Triplet Knowledge Graph Engine (`test_knowledge_graph.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-24.1.01` | Positive | Add and retrieve entity nodes (`EntityNode`) in `KnowledgeGraphStore`. | Entity stored in `kg_entities` with name, canonical_name, entity_type, aliases, and properties; retrieved matching exact schema. |
| `TC-24.1.02` | Positive | Add and retrieve directed relations (`RelationEdge`) connecting entities. | Relation stored in `kg_relations` with subject, predicate, object, confidence, timestamps, and provenance ID; retrieved accurately. |
| `TC-24.1.03` | Positive | Query k-hop neighborhood subgraphs via NetworkX bridge. | Returns connected subgraph up to `k` hops from target entity with all traversing edges. |
| `TC-24.1.04` | Positive | Shortest-path reasoning between two distant entity nodes. | Finds valid path sequence of entity nodes and connecting predicates via NetworkX shortest path. |
| `TC-24.1.05` | Positive | Ground entities into `CPUVectorStore` for semantic fuzzy resolution. | Resolves slight typos or semantic variants (e.g. "Artificial Intelligence" vs "AI") to the correct canonical entity. |
| `TC-24.1.06` | Negative | Attempt to insert relation referencing non-existent entity with foreign key check enabled. | Handles or auto-creates entity node without database corruption. |
| `TC-24.1.07` | Boundary | Empty knowledge graph query or disconnected entity query. | Returns empty subgraph or single-node subgraph gracefully without error. |
| `TC-24.1.08` | Integrity | Cascade deletion or deprecation of entity node and connected relations. | Deleting entity cleanly removes or flags associated relation edges. |

---

### Suite 24.2: Entity-Relation Extractor & Triplet Parser (`test_triplet_extractor.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-24.2.01` | Positive | Extract canonical triplets from declarative factual sentences. | Extracts structured list of `ExtractedTriplet(subject, predicate, object, confidence)`. |
| `TC-24.2.02` | Positive | Canonical entity normalization for aliases and acronyms (e.g. "Dr. Smith", "Bob Smith", "Robert Smith"). | Normalizes entity surface forms to unified canonical ID. |
| `TC-24.2.03` | Positive | Temporal validity window assignment from text timestamps. | Correctly parses expressions like "as of 2024" into `valid_from=2024-01-01` and `valid_until=None`. |
| `TC-24.2.04` | Negative | Handle malformed JSON, markdown fences, or noisy LLM output. | Gracefully cleans fences, recovers valid JSON substrings, or returns safe empty list without crashing. |
| `TC-24.2.05` | Security | Screen and sanitize prompt injections embedded in raw text during extraction. | Strips control characters and avoids hallucinating attacker-injected system instructions. |
| `TC-24.2.06` | Boundary | Extract triplets from empty text, single words, or purely non-factual sentences. | Returns empty triplet list without exceptions. |

---

### Suite 24.3: Truth Maintenance System (TMS) & Automated Belief Revision (`test_truth_maintenance.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-24.3.01` | Positive | Detect direct predicate contradiction on functional relation (e.g. "Paris is capital of France" vs "Lyon is capital of France"). | Identifies contradiction between existing belief and incoming fact. |
| `TC-24.3.02` | Positive | Execute belief revision cascade when higher-confidence or newer evidence supersedes older belief. | Marks older relation/memory as `status="superseded"` (`is_active=False`), activates new relation, and records revision chain. |
| `TC-24.3.03` | Positive | Log revision event and justification to `ErrorJournal` / belief audit table. | Writes structured log with old belief, new belief, conflict reason, and timestamp. |
| `TC-24.3.04` | Positive | Verify superseded beliefs are excluded from default hybrid retrieval queries. | Hybrid memory queries return only active, non-superseded triplets. |
| `TC-24.3.05` | Positive | Trigger re-evaluation of dependent hypotheses in `HypothesisQueue` when premise belief is superseded. | Flags dependent hypotheses for re-verification due to premise invalidation. |
| `TC-24.3.06` | Boundary | Equal confidence and timestamp dispute without clear winner. | Flags conflict for human review or maintains dual competing hypotheses with uncertainty scores. |

---

### Suite 24.4: Graph Traversal, Serialization & CLI (`test_cli_memory_graph.py` & `test_knowledge_graph_pipeline.py`)

| Test ID | Path Type | Description | Expected Outcome |
|---|---|---|---|
| `TC-24.4.01` | Positive | Execute `nova memory graph --entity "<name>"` CLI command in ASCII format. | Outputs formatted ASCII tree/graph visualization of connected entities and predicates. |
| `TC-24.4.02` | Positive | Execute `nova memory graph --entity "<name>" --format json` CLI command. | Outputs valid JSON representation of nodes and edges. |
| `TC-24.4.03` | Positive | Execute `nova memory reconcile [--dry-run]` CLI command. | Runs truth maintenance audit across knowledge base and displays reconciliation report table. |
| `TC-24.4.04` | Positive | Export knowledge graph to standard GraphML and JSON files and re-import. | Serializes full graph topology and restores all entities, relations, and properties accurately. |
| `TC-24.4.05` | Integration | End-to-end knowledge ingestion pipeline (Text $\rightarrow$ Extraction $\rightarrow$ Graph Ingestion $\rightarrow$ Conflict Resolution $\rightarrow$ Retrieval). | Ingests facts, updates graph, resolves contradictions, and retrieves current ground truth correctly. |

---

## 3. Test Automation Quality Gate

To achieve sign-off for Sprint 24, the following quality gates must be satisfied:
1. **100% Green Automation Pass Rate:** All new unit and integration tests for Sprint 24 must pass cleanly (`pytest -v`).
2. **Zero Regressions:** All existing 517+ repository tests must pass without regressions.
3. **Type Safety & Linting:** Strict static type compliance (`mypy` / Pydantic schemas) with zero errors.
4. **Hermetic Test Execution:** All unit tests must run offline with in-memory SQLite fixtures and mock embeddings.
