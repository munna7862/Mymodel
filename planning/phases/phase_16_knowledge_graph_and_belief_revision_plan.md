# Phase 16 Architecture Plan: Entity-Relation Knowledge Graph & Automated Belief Revision

## Overview & Goal
Build an authoritative, relational Entity-Relationship Knowledge Graph inside SQLite and establish an automated Truth Maintenance System (TMS) that identifies factual contradictions, deprecates superseded memories, and updates belief weights across NOVA's cognitive graph.

---

## Technical Challenges & Architecture Guardrails

1. **Relational Triplet Storage:** Efficient querying of entities, predicates, and objects with confidence metrics, bidirectional relationships, and temporal intervals.
2. **Entity Resolution & Normalization:** Resolving synonyms, acronyms, and aliases into unified canonical entity identifiers.
3. **Non-Destructive Belief Revision:** When new facts contradict older beliefs, the Truth Maintenance System must soft-deprecate (`status="superseded"`) rather than destructively delete, preserving full cognitive history in `ErrorJournal`.
4. **Graph-Enhanced Hybrid Retrieval:** Combining vector similarity with k-hop knowledge graph neighborhood traversal for context enrichment.

---

## Sprint Mapping & Deliverables

| Sprint | Focus Area | Core Deliverables | Estimated Effort |
|---|---|---|---|
| **Sprint 24** | **Knowledge Graph & Automated Belief Revision** | - `KnowledgeGraphStore` (SQLite + NetworkX)<br>- `EntityRelationExtractor`<br>- `TruthMaintenanceEngine` (TMS)<br>- CLI commands `nova memory graph` & `reconcile` | 5–6 Days |

---

## Component Architecture

```mermaid
flowchart TD
    M[Raw Memories & Web Chunks] --> ERE[EntityRelationExtractor]
    ERE --> KG[(SQLite Knowledge Graph<br/>kg_entities & kg_relations)]
    KG --> TMS[Truth Maintenance System<br/>Contradiction Detection & Deprecation]
    TMS --> EJ[Error Journal & Belief History]
    KG --> HR[Graph-Augmented Hybrid Retrieval]
    HR --> AG[Agent Context Window]
```
