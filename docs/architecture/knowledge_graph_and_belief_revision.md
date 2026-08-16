# Architecture Specification: Entity-Relation Knowledge Graph & Truth Maintenance System

## System Metadata
- **Sprint:** Sprint 24 (Phase 16)
- **Component:** `src/nova/memory/knowledge_graph.py`, `src/nova/memory/triplet_extractor.py`, `src/nova/memory/truth_maintenance.py`
- **Author:** Dev Architect & Senior SDE
- **Status:** APPROVED & ACTIVE

---

## 1. Architectural Overview & Design Principles

The Phase 16 Knowledge Graph and Truth Maintenance System (TMS) equips Project NOVA with a high-fidelity symbolic reasoning substrate that bridges raw episodic memories, web research findings, semantic embeddings, and automated belief revision.

```mermaid
flowchart TD
    Raw[Unstructured Text / Memories / Web Dossiers] --> Extractor[EntityRelationExtractor & Normalizer]
    Extractor --> Triplets[ExtractedTriplets (Subject, Predicate, Object)]
    Triplets --> TMS[TruthMaintenanceEngine]
    
    subgraph Storage [Authoritative Storage Substrate]
        SQLite[(SQLite kg_entities & kg_relations)]
        Vectors[CPUVectorStore Grounding]
        Memories[(Authoritative memories Table)]
    end

    TMS --> |Contradiction Check| SQLite
    TMS --> |Entity Grounding| Vectors
    
    alt Contradiction Detected (Higher Confidence/Newer)
        TMS --> |Mark status='superseded' / is_active=False| SQLite
        TMS --> |Cascade Deprecation| Memories
        TMS --> |Audit Trail| Journal[ErrorJournalStore]
        TMS --> |Premise Invalidation| HypoQueue[HypothesisQueue Re-evaluation]
        TMS --> |Insert New Ground Truth| SQLite
    else Coherent Fact
        TMS --> |Insert Active Relation| SQLite
    end

    SQLite --> NetX[NetworkX MultiDiGraph Bridge]
    NetX --> Queries[k-Hop Subgraphs, Path Reasoning & Degree Centrality]
```

---

## 2. Component Design

### 2.1 Relational SQLite Schema (`kg_entities` & `kg_relations`)
- **`kg_entities`**: Stores canonical node names, entity types (concept, person, location, topic), aliases list (JSON), and arbitrary metadata properties. Multi-column indexes on `(canonical_name, entity_type)` guarantee fast node lookups and deduplication.
- **`kg_relations`**: Directed relational edges connecting `subject_id` and `object_id` with predicate, confidence, edge weight, temporal validity window (`valid_from`, `valid_until`), lifecycle status (`ACTIVE`, `SUPERSEDED`, `CONTRADICTED`), provenance metadata, and foreign-key link to source memory records.

### 2.2 NetworkX MultiDiGraph Bridge & Reasoning Engine
- Converts stored relational tables into in-memory `nx.MultiDiGraph` on demand.
- Supports $k$-hop neighborhood expansion (using single-source shortest path radius search).
- Enables shortest-path reasoning between arbitrary concepts with bi-directional predicate tracing.
- Serializes subgraphs into standard formats (GraphML XML and nested JSON).

### 2.3 Semantic Entity Grounding
- Seamlessly resolves surface-form aliases, acronyms, and slight typos by coupling canonical string normalization with `CPUVectorStore` cosine similarity lookups.

### 2.4 Entity-Relation Extraction & Canonical Normalization
- `CanonicalEntityNormalizer` strips honorifics and articles, resolves standardized technical and geopolitical acronyms (e.g. AI $\rightarrow$ Artificial Intelligence), and canonicalizes predicate verbs (e.g. "authored", "wrote" $\rightarrow$ "author_of").
- `TemporalValidityParser` extracts temporal boundaries from natural language expressions ("as of 2024", "from 2020-2023").
- Fallback regex and declarative pattern rules guarantee 100% offline extraction resilience if LLM services are unavailable.

### 2.5 Truth Maintenance System (TMS) & Belief Revision Cascade
- **Functional Predicate Checks**: Enforces single-valued constraints on functional relations (`capital_of`, `president_of`, `headquarters_of`, `current_version`).
- **Negation & Mutually Exclusive Antonyms**: Detects opposing claims (`supports` vs `opposes`, `is_alive` vs `is_deceased`, `enabled` vs `disabled`).
- **Confidence & Recency Arbitration**: Newer or higher-confidence evidence automatically soft-deprecates conflicting older records (`status="superseded"` and `is_active=False`).
- **Cascading Invalidation**: Automatically updates linked memory records, logs justification to `ErrorJournalStore` under `ErrorCause.OUTDATED_KNOWLEDGE`, and resets dependent hypothesis states in `HypothesisQueue`.
