# Sprint 24: API Contracts & Data Schemas

## Document Metadata
- **Sprint:** Sprint 24 (Entity-Relation Knowledge Graph, Automated Belief Revision & Conflict Resolution)
- **Phase:** Phase 16 (Entity-Relation Knowledge Graph & Truth Maintenance)
- **Author:** Dev Architect & Senior SDE
- **Status:** APPROVED & LOCKED FOR RELEASE

---

## 1. Domain Entities & Pydantic Validation Schemas

### `EntityNodeCreate`
```python
class EntityNodeCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=256, description="Entity display name.")
    canonical_name: Optional[str] = Field(default=None, description="Normalized canonical identifier.")
    entity_type: str = Field(default="concept", description="Entity category (e.g. person, location, concept).")
    aliases: list[str] = Field(default_factory=list, description="Known aliases, acronyms, or synonyms.")
    properties: Dict[str, Any] = Field(default_factory=dict, description="Arbitrary typed metadata attributes.")
```

### `EntityNode`
```python
class EntityNode(BaseModel):
    id: str = Field(..., description="Unique UUID of entity node.")
    name: str = Field(..., description="Entity name.")
    canonical_name: str = Field(..., description="Canonical normalized name.")
    entity_type: str = Field(default="concept", description="Entity category.")
    aliases: list[str] = Field(default_factory=list, description="Aliases and synonyms.")
    properties: Dict[str, Any] = Field(default_factory=dict, description="Key-value property attributes.")
    created_at: datetime = Field(..., description="Timestamp of node registration.")
    updated_at: datetime = Field(..., description="Timestamp of last update.")
    is_active: bool = Field(default=True, description="Whether entity is currently active.")
```

### `RelationEdgeCreate`
```python
class RelationEdgeCreate(BaseModel):
    subject: str = Field(..., min_length=1, description="Subject entity name.")
    predicate: str = Field(..., min_length=1, description="Relation predicate name (e.g. 'is_a', 'causes').")
    object: str = Field(..., min_length=1, description="Object entity name.")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="Confidence score (0.0 to 1.0).")
    weight: float = Field(default=1.0, ge=0.0, description="Graph edge weight.")
    valid_from: Optional[datetime] = Field(default=None, description="Start of temporal validity.")
    valid_until: Optional[datetime] = Field(default=None, description="End of temporal validity.")
    status: MemoryStatus = Field(default=MemoryStatus.ACTIVE, description="Lifecycle status.")
    provenance: Dict[str, Any] = Field(default_factory=dict, description="Origin provenance trace.")
    memory_id: Optional[str] = Field(default=None, description="Associated memory UUID.")
```

### `RelationEdge`
```python
class RelationEdge(BaseModel):
    id: str = Field(..., description="Unique UUID of relation edge.")
    subject_id: str = Field(..., description="Subject entity UUID.")
    subject_name: str = Field(..., description="Subject entity display name.")
    predicate: str = Field(..., description="Predicate relation verb/type.")
    object_id: str = Field(..., description="Object entity UUID.")
    object_name: str = Field(..., description="Object entity display name.")
    confidence: float = Field(default=1.0, description="Confidence score.")
    weight: float = Field(default=1.0, description="Edge weight.")
    valid_from: Optional[datetime] = Field(default=None, description="Temporal validity start.")
    valid_until: Optional[datetime] = Field(default=None, description="Temporal validity expiration.")
    status: str = Field(default=MemoryStatus.ACTIVE.value, description="Status code.")
    provenance: Dict[str, Any] = Field(default_factory=dict, description="Provenance metadata.")
    memory_id: Optional[str] = Field(default=None, description="Linked memory record ID.")
    created_at: datetime = Field(..., description="Timestamp of relation registration.")
    updated_at: datetime = Field(..., description="Timestamp of last update.")
    is_active: bool = Field(default=True, description="Whether relation is currently active.")
```

### `ExtractedTriplet`
```python
class ExtractedTriplet(BaseModel):
    subject: str = Field(..., min_length=1, description="Subject entity name.")
    predicate: str = Field(..., min_length=1, description="Predicate/relation name.")
    object: str = Field(..., min_length=1, description="Object entity or value.")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="Extraction confidence score.")
    valid_from: Optional[datetime] = Field(default=None, description="Beginning of fact validity.")
    valid_until: Optional[datetime] = Field(default=None, description="Expiration of fact validity.")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Additional context or provenance.")
```

---

## 2. Service Interface Contracts

### `KnowledgeGraphStore`
- `async def add_entity(entity_in: EntityNodeCreate) -> EntityNode`
- `async def get_or_create_entity(name: str, entity_type: str = "concept", aliases: Optional[list[str]] = None, properties: Optional[Dict[str, Any]] = None) -> EntityNode`
- `async def get_entity(entity_id_or_name: str) -> Optional[EntityNode]`
- `async def search_entities(query: str, limit: int = 10, active_only: bool = True) -> list[EntityNode]`
- `async def delete_entity(entity_id: str, hard_delete: bool = False) -> bool`
- `async def add_relation(relation_in: RelationEdgeCreate) -> RelationEdge`
- `async def get_relation(relation_id: str) -> Optional[RelationEdge]`
- `async def find_relations(subject: Optional[str] = None, predicate: Optional[str] = None, object_: Optional[str] = None, active_only: bool = True, limit: int = 100) -> list[RelationEdge]`
- `async def update_relation_status(relation_id: str, status: Union[MemoryStatus, str], is_active: Optional[bool] = None) -> Optional[RelationEdge]`
- `async def to_networkx_graph(active_only: bool = True) -> nx.MultiDiGraph`
- `async def get_k_hop_neighborhood(entity_name: str, max_hops: int = 2, active_only: bool = True) -> KnowledgeGraphSubgraph`
- `async def find_shortest_path(source_entity: str, target_entity: str, active_only: bool = True) -> Optional[list[Dict[str, Any]]]`
- `async def ground_entity(query_name: str, threshold: float = 0.65) -> Optional[EntityNode]`
- `async def export_json(active_only: bool = True) -> Dict[str, Any]`
- `async def import_json(data: Union[Dict[str, Any], str]) -> int`
- `async def export_graphml(filepath: str, active_only: bool = True) -> None`
- `async def import_graphml(filepath: str) -> int`

### `EntityRelationExtractor`
- `def extract_from_text(text: str, source_id: Optional[str] = None, default_confidence: float = 1.0) -> list[ExtractedTriplet]`

### `TruthMaintenanceEngine`
- `async def ingest_triplet(triplet: ExtractedTriplet, auto_resolve: bool = True) -> Tuple[Optional[RelationEdge], Optional[BeliefConflict]]`
- `async def ingest_triplets_batch(triplets: Sequence[ExtractedTriplet], auto_resolve: bool = True) -> List[Tuple[Optional[RelationEdge], Optional[BeliefConflict]]]`
- `async def reconcile_all(dry_run: bool = False) -> list[BeliefConflict]`

---

## 3. CLI Subcommands

```bash
# Graph inspection & subgraphs
nova memory graph [--entity "<name>"] [--hops 2] [--format ascii|json|graphml] [--export <path>] [--db-path <path>]

# Truth maintenance reconciliation & contradiction audits
nova memory reconcile [--dry-run] [--db-path <path>] [--json]

# Graph export
nova memory export --output <path> [--format json|graphml] [--db-path <path>]
```
