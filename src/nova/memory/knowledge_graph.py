"""Authoritative asynchronous SQLite Knowledge Graph Store with NetworkX graph reasoning."""

from __future__ import annotations

import json
import logging
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncGenerator, Dict, List, Optional, Sequence, Tuple, Union

import networkx as nx
from sqlalchemy import delete, desc, func, select, update as sa_update
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from nova.memory.migrations import ensure_db_directory, init_db
from nova.memory.models import (
    EntityDBModel,
    EntityNode,
    EntityNodeCreate,
    ExtractedTriplet,
    KnowledgeGraphSubgraph,
    MemoryStatus,
    RelationDBModel,
    RelationEdge,
    RelationEdgeCreate,
)
from nova.memory.vector_store import CPUEmbeddingPipeline, VectorStore

logger = logging.getLogger("nova.memory.knowledge_graph")


class KnowledgeGraphStore:
    """Production-grade asynchronous SQLite store for entity-relationship knowledge graphs."""

    def __init__(
        self,
        db_url: str = "sqlite+aiosqlite:///data/nova.db",
        engine: Optional[AsyncEngine] = None,
        session_factory: Optional[async_sessionmaker[AsyncSession]] = None,
        vector_store: Optional[VectorStore] = None,
        embedding_pipeline: Optional[CPUEmbeddingPipeline] = None,
        echo: bool = False,
    ) -> None:
        """Initialize KnowledgeGraphStore.

        Args:
            db_url: Async SQLite database connection URL.
            engine: Optional shared SQLAlchemy AsyncEngine.
            session_factory: Optional shared sessionmaker.
            vector_store: Optional vector store for entity grounding.
            embedding_pipeline: Optional CPU embedding pipeline.
            echo: SQL query logging echo flag.
        """
        self._raw_url = db_url
        self._echo = echo
        self._engine: Optional[AsyncEngine] = engine
        self._session_factory: Optional[async_sessionmaker[AsyncSession]] = session_factory
        self._vector_store = vector_store
        self._embedding_pipeline = embedding_pipeline or (vector_store.embedding_pipeline if vector_store else None)
        self._initialized = False

    @property
    def engine(self) -> AsyncEngine:
        """Get or initialize the underlying AsyncEngine."""
        if self._engine is None:
            ensure_db_directory(self._raw_url)
            self._engine = create_async_engine(
                self._raw_url,
                echo=self._echo,
                future=True,
            )
            self._session_factory = async_sessionmaker(
                bind=self._engine,
                expire_on_commit=False,
                class_=AsyncSession,
            )
        return self._engine

    @property
    def session_factory(self) -> async_sessionmaker[AsyncSession]:
        """Get or initialize the sessionmaker."""
        if self._session_factory is None:
            _ = self.engine
        assert self._session_factory is not None
        return self._session_factory

    async def initialize(self) -> None:
        """Initialize database tables idempotently."""
        if not self._initialized:
            await init_db(self.engine)
            self._initialized = True

    @asynccontextmanager
    async def session(self) -> AsyncGenerator[AsyncSession, None]:
        """Provide a transactional asynchronous database session scope."""
        if not self._initialized:
            await self.initialize()

        async with self.session_factory() as sess:
            try:
                yield sess
                await sess.commit()
            except Exception as e:
                await sess.rollback()
                logger.error("Knowledge Graph session rollback due to exception: %s", e)
                raise

    # --------------------------------------------------------------------------
    # Entity Node Management
    # --------------------------------------------------------------------------

    @staticmethod
    def normalize_name(name: str) -> str:
        """Produce deterministic canonical entity key (lowercase, stripped)."""
        return " ".join(name.strip().lower().split())

    async def add_entity(self, entity_in: EntityNodeCreate) -> EntityNode:
        """Register a new entity node or return existing matching canonical name."""
        canonical = entity_in.canonical_name or self.normalize_name(entity_in.name)

        async with self.session() as sess:
            stmt = select(EntityDBModel).where(
                EntityDBModel.canonical_name == canonical,
                EntityDBModel.is_active.is_(True),
            )
            res = await sess.execute(stmt)
            existing = res.scalar_one_or_none()

            if existing:
                # Merge aliases and properties
                updated_aliases = list(set(existing.aliases + entity_in.aliases))
                merged_props = dict(existing.properties)
                merged_props.update(entity_in.properties)
                existing.aliases = updated_aliases
                existing.properties = merged_props
                existing.updated_at = datetime.now(timezone.utc)
                await sess.flush()
                return EntityNode.from_orm_model(existing)

            db_entity = EntityDBModel(
                id=str(uuid.uuid4()),
                name=entity_in.name.strip(),
                canonical_name=canonical,
                entity_type=entity_in.entity_type,
                aliases_raw=json.dumps(entity_in.aliases),
                properties_raw=json.dumps(entity_in.properties),
                created_at=datetime.now(timezone.utc),
                updated_at=datetime.now(timezone.utc),
                is_active=True,
            )
            sess.add(db_entity)
            await sess.flush()
            node = EntityNode.from_orm_model(db_entity)

        # Index in vector store if available
        if self._vector_store:
            try:
                self._vector_store.add(
                    memory_id=f"entity:{node.id}",
                    content=f"{node.name} ({node.entity_type}): {', '.join(node.aliases)}",
                    metadata={"entity_id": node.id, "name": node.name, "canonical_name": node.canonical_name},
                )
            except Exception as e:
                logger.debug("Failed to index entity in vector store: %s", e)

        return node

    async def get_or_create_entity(
        self,
        name: str,
        entity_type: str = "concept",
        aliases: Optional[list[str]] = None,
        properties: Optional[Dict[str, Any]] = None,
    ) -> EntityNode:
        """Retrieve existing entity by name/canonical or create a new node."""
        canonical = self.normalize_name(name)

        async with self.session() as sess:
            stmt = select(EntityDBModel).where(
                EntityDBModel.canonical_name == canonical,
                EntityDBModel.is_active.is_(True),
            )
            res = await sess.execute(stmt)
            existing = res.scalar_one_or_none()
            if existing:
                return EntityNode.from_orm_model(existing)

        return await self.add_entity(
            EntityNodeCreate(
                name=name,
                canonical_name=canonical,
                entity_type=entity_type,
                aliases=aliases or [],
                properties=properties or {},
            )
        )

    async def get_entity(self, entity_id_or_name: str) -> Optional[EntityNode]:
        """Fetch entity by UUID or exact name / canonical name."""
        canonical = self.normalize_name(entity_id_or_name)
        async with self.session() as sess:
            stmt = select(EntityDBModel).where(
                (EntityDBModel.id == entity_id_or_name)
                | (EntityDBModel.name == entity_id_or_name)
                | (EntityDBModel.canonical_name == canonical)
            )
            res = await sess.execute(stmt)
            item = res.scalar_one_or_none()
            return EntityNode.from_orm_model(item) if item else None

    async def search_entities(
        self,
        query: str,
        limit: int = 10,
        active_only: bool = True,
    ) -> list[EntityNode]:
        """Search entities by substring, canonical name, or aliases."""
        canonical = f"%{self.normalize_name(query)}%"
        pattern = f"%{query.strip()}%"

        async with self.session() as sess:
            stmt = select(EntityDBModel).where(
                (EntityDBModel.name.ilike(pattern))
                | (EntityDBModel.canonical_name.ilike(canonical))
                | (EntityDBModel.aliases_raw.ilike(pattern))
            )
            if active_only:
                stmt = stmt.where(EntityDBModel.is_active.is_(True))
            stmt = stmt.limit(limit)

            res = await sess.execute(stmt)
            items = res.scalars().all()
            return [EntityNode.from_orm_model(item) for item in items]

    async def ground_entity(
        self,
        query_name: str,
        threshold: float = 0.65,
    ) -> Optional[EntityNode]:
        """Fuzzy/semantic entity resolution resolving surface forms or typos to canonical nodes."""
        # 1. Exact canonical check
        canonical = self.normalize_name(query_name)
        exact = await self.get_entity(canonical)
        if exact:
            return exact

        # 2. Substring & alias matching
        candidates = await self.search_entities(query_name, limit=10)
        if candidates:
            # Check exact alias match first
            for cand in candidates:
                if any(alias.lower() == query_name.lower() for alias in cand.aliases):
                    return cand
            # Check substring match
            for cand in candidates:
                if (
                    cand.name.lower() in query_name.lower()
                    or query_name.lower() in cand.name.lower()
                    or any(query_name.lower() in alias.lower() for alias in cand.aliases)
                ):
                    return cand

        # 3. Vector grounding via CPUVectorStore if attached
        if self._vector_store:
            results = self._vector_store.search(query=query_name, top_k=5, min_similarity=threshold)
            for res in results:
                entity_id = res.metadata.get("entity_id") or res.memory_id.replace("entity:", "")
                if entity_id:
                    ent = await self.get_entity(entity_id)
                    if ent:
                        return ent

        return None

    async def delete_entity(self, entity_id: str, hard_delete: bool = False) -> bool:
        """Delete or deactivate entity node and associated relations."""
        async with self.session() as sess:
            stmt = select(EntityDBModel).where(EntityDBModel.id == entity_id)
            res = await sess.execute(stmt)
            item = res.scalar_one_or_none()
            if not item:
                return False

            if hard_delete:
                # Delete relations
                await sess.execute(
                    delete(RelationDBModel).where(
                        (RelationDBModel.subject_id == entity_id) | (RelationDBModel.object_id == entity_id)
                    )
                )
                await sess.delete(item)
            else:
                item.is_active = False
                item.updated_at = datetime.now(timezone.utc)
                # Deactivate relations
                await sess.execute(
                    sa_update(RelationDBModel)
                    .where((RelationDBModel.subject_id == entity_id) | (RelationDBModel.object_id == entity_id))
                    .values(is_active=False, updated_at=datetime.now(timezone.utc))
                )
            return True

    # --------------------------------------------------------------------------
    # Relation Edge Management
    # --------------------------------------------------------------------------

    async def add_relation(self, relation_in: RelationEdgeCreate) -> RelationEdge:
        """Register a directed relation edge between subject and object entities."""
        sub_node = await self.get_or_create_entity(relation_in.subject)
        obj_node = await self.get_or_create_entity(relation_in.object)

        async with self.session() as sess:
            # Check if exact active relation already exists
            stmt = select(RelationDBModel).where(
                RelationDBModel.subject_id == sub_node.id,
                RelationDBModel.predicate == relation_in.predicate.strip().lower(),
                RelationDBModel.object_id == obj_node.id,
                RelationDBModel.status == relation_in.status.value,
                RelationDBModel.is_active.is_(True),
            )
            res = await sess.execute(stmt)
            existing = res.scalar_one_or_none()

            if existing:
                # Update confidence and timestamp
                existing.confidence = max(existing.confidence, relation_in.confidence)
                existing.weight = relation_in.weight
                existing.valid_from = relation_in.valid_from or existing.valid_from
                existing.valid_until = relation_in.valid_until or existing.valid_until
                existing.updated_at = datetime.now(timezone.utc)
                await sess.flush()
                return RelationEdge.from_orm_model(existing)

            db_rel = RelationDBModel(
                id=str(uuid.uuid4()),
                subject_id=sub_node.id,
                subject_name=sub_node.name,
                predicate=relation_in.predicate.strip().lower(),
                object_id=obj_node.id,
                object_name=obj_node.name,
                confidence=relation_in.confidence,
                weight=relation_in.weight,
                valid_from=relation_in.valid_from,
                valid_until=relation_in.valid_until,
                status=relation_in.status.value,
                provenance_raw=json.dumps(relation_in.provenance),
                memory_id=relation_in.memory_id,
                created_at=datetime.now(timezone.utc),
                updated_at=datetime.now(timezone.utc),
                is_active=True,
            )
            sess.add(db_rel)
            await sess.flush()
            return RelationEdge.from_orm_model(db_rel)

    async def get_relation(self, relation_id: str) -> Optional[RelationEdge]:
        """Fetch relation by UUID."""
        async with self.session() as sess:
            stmt = select(RelationDBModel).where(RelationDBModel.id == relation_id)
            res = await sess.execute(stmt)
            item = res.scalar_one_or_none()
            return RelationEdge.from_orm_model(item) if item else None

    async def find_relations(
        self,
        subject: Optional[str] = None,
        predicate: Optional[str] = None,
        object_: Optional[str] = None,
        active_only: bool = True,
        limit: int = 100,
    ) -> list[RelationEdge]:
        """Query relations with optional subject, predicate, and object filters."""
        async with self.session() as sess:
            stmt = select(RelationDBModel)

            if subject:
                sub_canon = self.normalize_name(subject)
                sub_stmt = select(EntityDBModel.id).where(EntityDBModel.canonical_name == sub_canon)
                sub_res = await sess.execute(sub_stmt)
                sub_ids = sub_res.scalars().all()
                if sub_ids:
                    stmt = stmt.where(
                        (RelationDBModel.subject_id.in_(sub_ids))
                        | (RelationDBModel.subject_name.ilike(f"%{subject.strip()}%"))
                    )
                else:
                    stmt = stmt.where(RelationDBModel.subject_name.ilike(f"%{subject.strip()}%"))

            if predicate:
                stmt = stmt.where(RelationDBModel.predicate == predicate.strip().lower())

            if object_:
                obj_canon = self.normalize_name(object_)
                obj_stmt = select(EntityDBModel.id).where(EntityDBModel.canonical_name == obj_canon)
                obj_res = await sess.execute(obj_stmt)
                obj_ids = obj_res.scalars().all()
                if obj_ids:
                    stmt = stmt.where(
                        (RelationDBModel.object_id.in_(obj_ids))
                        | (RelationDBModel.object_name.ilike(f"%{object_.strip()}%"))
                    )
                else:
                    stmt = stmt.where(RelationDBModel.object_name.ilike(f"%{object_.strip()}%"))

            if active_only:
                stmt = stmt.where(
                    RelationDBModel.is_active.is_(True),
                    RelationDBModel.status == MemoryStatus.ACTIVE.value,
                )

            stmt = stmt.order_by(desc(RelationDBModel.confidence), desc(RelationDBModel.created_at)).limit(limit)
            res = await sess.execute(stmt)
            items = res.scalars().all()
            return [RelationEdge.from_orm_model(item) for item in items]

    async def update_relation_status(
        self,
        relation_id: str,
        status: Union[MemoryStatus, str],
        is_active: Optional[bool] = None,
    ) -> Optional[RelationEdge]:
        """Update lifecycle status and active flag of a relation edge."""
        status_val = status.value if isinstance(status, MemoryStatus) else str(status)
        async with self.session() as sess:
            stmt = select(RelationDBModel).where(RelationDBModel.id == relation_id)
            res = await sess.execute(stmt)
            item = res.scalar_one_or_none()
            if not item:
                return None

            item.status = status_val
            if is_active is not None:
                item.is_active = is_active
            elif status_val in (MemoryStatus.SUPERSEDED.value, MemoryStatus.CONTRADICTED.value, MemoryStatus.ARCHIVED.value):
                item.is_active = False

            item.updated_at = datetime.now(timezone.utc)
            await sess.flush()
            return RelationEdge.from_orm_model(item)

    async def delete_relation(self, relation_id: str, hard_delete: bool = False) -> bool:
        """Delete or deactivate relation edge."""
        async with self.session() as sess:
            stmt = select(RelationDBModel).where(RelationDBModel.id == relation_id)
            res = await sess.execute(stmt)
            item = res.scalar_one_or_none()
            if not item:
                return False

            if hard_delete:
                await sess.delete(item)
            else:
                item.is_active = False
                item.status = MemoryStatus.ARCHIVED.value
                item.updated_at = datetime.now(timezone.utc)
            return True

    # --------------------------------------------------------------------------
    # NetworkX Graph Reasoning & Traversal Bridge
    # --------------------------------------------------------------------------

    async def to_networkx_graph(self, active_only: bool = True) -> nx.MultiDiGraph:
        """Build an in-memory NetworkX MultiDiGraph representing the current graph."""
        graph = nx.MultiDiGraph()

        async with self.session() as sess:
            ent_stmt = select(EntityDBModel)
            if active_only:
                ent_stmt = ent_stmt.where(EntityDBModel.is_active.is_(True))
            ent_res = await sess.execute(ent_stmt)
            entities = ent_res.scalars().all()

            for ent in entities:
                graph.add_node(
                    ent.name,
                    id=ent.id,
                    canonical_name=ent.canonical_name,
                    entity_type=ent.entity_type,
                    aliases=ent.aliases,
                    properties=ent.properties,
                    created_at=ent.created_at.isoformat(),
                    is_active=ent.is_active,
                )

            rel_stmt = select(RelationDBModel)
            if active_only:
                rel_stmt = rel_stmt.where(
                    RelationDBModel.is_active.is_(True),
                    RelationDBModel.status == MemoryStatus.ACTIVE.value,
                )
            rel_res = await sess.execute(rel_stmt)
            relations = rel_res.scalars().all()

            for rel in relations:
                graph.add_edge(
                    rel.subject_name,
                    rel.object_name,
                    key=rel.id,
                    predicate=rel.predicate,
                    confidence=rel.confidence,
                    weight=rel.weight,
                    status=rel.status,
                    valid_from=rel.valid_from.isoformat() if rel.valid_from else None,
                    valid_until=rel.valid_until.isoformat() if rel.valid_until else None,
                    memory_id=rel.memory_id,
                )

        return graph

    async def get_k_hop_neighborhood(
        self,
        entity_name: str,
        max_hops: int = 2,
        active_only: bool = True,
    ) -> KnowledgeGraphSubgraph:
        """Extract a k-hop neighborhood subgraph centered on a specific entity."""
        graph = await self.to_networkx_graph(active_only=active_only)

        # Resolve entity name match
        matched_node = None
        for node in graph.nodes:
            if node.lower() == entity_name.strip().lower() or self.normalize_name(node) == self.normalize_name(entity_name):
                matched_node = node
                break

        if matched_node is None:
            # Check if entity exists in db
            ent = await self.get_entity(entity_name)
            if not ent:
                return KnowledgeGraphSubgraph(
                    center_entity=entity_name,
                    nodes=[],
                    edges=[],
                    metadata={"hops": max_hops, "total_nodes": 0, "total_edges": 0},
                )
            matched_node = ent.name
            graph.add_node(matched_node, id=ent.id, canonical_name=ent.canonical_name, entity_type=ent.entity_type)

        # Compute k-hop undirected radius neighborhood
        undirected = graph.to_undirected(as_view=True)
        try:
            lengths = nx.single_source_shortest_path_length(undirected, matched_node, cutoff=max_hops)
            neighbor_nodes = set(lengths.keys())
        except Exception:
            neighbor_nodes = {matched_node}

        sub_nodes: list[EntityNode] = []
        for n in neighbor_nodes:
            if n in graph.nodes:
                data = graph.nodes[n]
                sub_nodes.append(
                    EntityNode(
                        id=data.get("id", str(uuid.uuid4())),
                        name=n,
                        canonical_name=data.get("canonical_name", self.normalize_name(n)),
                        entity_type=data.get("entity_type", "concept"),
                        aliases=data.get("aliases", []),
                        properties=data.get("properties", {}),
                        created_at=datetime.fromisoformat(data["created_at"]) if "created_at" in data else datetime.now(timezone.utc),
                        updated_at=datetime.now(timezone.utc),
                        is_active=data.get("is_active", True),
                    )
                )

        sub_edges: list[RelationEdge] = []
        for u, v, key, data in graph.edges(keys=True, data=True):
            if u in neighbor_nodes and v in neighbor_nodes:
                sub_edges.append(
                    RelationEdge(
                        id=key,
                        subject_id=graph.nodes[u].get("id", ""),
                        subject_name=u,
                        predicate=data.get("predicate", "related_to"),
                        object_id=graph.nodes[v].get("id", ""),
                        object_name=v,
                        confidence=float(data.get("confidence", 1.0)),
                        weight=float(data.get("weight", 1.0)),
                        valid_from=datetime.fromisoformat(data["valid_from"]) if data.get("valid_from") else None,
                        valid_until=datetime.fromisoformat(data["valid_until"]) if data.get("valid_until") else None,
                        status=data.get("status", MemoryStatus.ACTIVE.value),
                        provenance={},
                        memory_id=data.get("memory_id"),
                        created_at=datetime.now(timezone.utc),
                        updated_at=datetime.now(timezone.utc),
                        is_active=True,
                    )
                )

        return KnowledgeGraphSubgraph(
            center_entity=matched_node,
            nodes=sub_nodes,
            edges=sub_edges,
            metadata={
                "hops": max_hops,
                "total_nodes": len(sub_nodes),
                "total_edges": len(sub_edges),
            },
        )

    async def find_shortest_path(
        self,
        source_entity: str,
        target_entity: str,
        active_only: bool = True,
    ) -> Optional[list[Dict[str, Any]]]:
        """Find the shortest reasoning path between two entities in the knowledge graph."""
        graph = await self.to_networkx_graph(active_only=active_only)

        # Match nodes
        src_node, tgt_node = None, None
        for node in graph.nodes:
            if self.normalize_name(node) == self.normalize_name(source_entity):
                src_node = node
            if self.normalize_name(node) == self.normalize_name(target_entity):
                tgt_node = node

        if not src_node or not tgt_node:
            return None

        # Convert to undirected view for bi-directional path discovery
        undirected = graph.to_undirected(as_view=True)
        try:
            path_nodes = nx.shortest_path(undirected, source=src_node, target=tgt_node)
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            return None

        steps: list[Dict[str, Any]] = []
        for i in range(len(path_nodes) - 1):
            u, v = path_nodes[i], path_nodes[i + 1]
            # Check edge direction in directed graph
            predicates: list[str] = []
            if graph.has_edge(u, v):
                predicates.extend([d.get("predicate", "related_to") for d in graph.get_edge_data(u, v).values()])
                direction = "forward"
            elif graph.has_edge(v, u):
                predicates.extend([d.get("predicate", "related_to") for d in graph.get_edge_data(v, u).values()])
                direction = "reverse"
            else:
                direction = "undirected"
                predicates = ["related_to"]

            steps.append(
                {
                    "step": i + 1,
                    "from_node": u,
                    "to_node": v,
                    "direction": direction,
                    "predicates": predicates,
                }
            )

        return steps

    # --------------------------------------------------------------------------
    # Semantic Entity Grounding
    # --------------------------------------------------------------------------

    async def ground_entity(
        self,
        query_name: str,
        threshold: float = 0.65,
    ) -> Optional[EntityNode]:
        """Fuzzy/semantic entity resolution resolving surface forms or typos to canonical nodes."""
        # 1. Exact canonical check
        canonical = self.normalize_name(query_name)
        exact = await self.get_entity(canonical)
        if exact:
            return exact

        # 2. Substring matching
        candidates = await self.search_entities(query_name, limit=5)
        if candidates:
            for cand in candidates:
                if (
                    cand.name.lower() in query_name.lower()
                    or query_name.lower() in cand.name.lower()
                    or any(alias.lower() in query_name.lower() for alias in cand.aliases)
                ):
                    return cand

        # 3. Vector grounding via CPUVectorStore if attached
        if self._vector_store:
            results = self._vector_store.search(query=query_name, top_k=3, min_similarity=threshold)
            for res in results:
                entity_id = res.metadata.get("entity_id")
                if entity_id:
                    ent = await self.get_entity(entity_id)
                    if ent:
                        return ent

        return None

    async def close(self) -> None:
        """Close and dispose of the underlying database engine connections."""
        if self._engine is not None:
            await self._engine.dispose()
            self._engine = None
            self._session_factory = None
            self._initialized = False

    # --------------------------------------------------------------------------
    # Serialization & GraphML / JSON Import / Export
    # --------------------------------------------------------------------------

    async def export_json(self, active_only: bool = True) -> Dict[str, Any]:
        """Export entire knowledge graph as structured JSON dictionary."""
        graph = await self.to_networkx_graph(active_only=active_only)
        nodes = []
        for n, d in graph.nodes(data=True):
            nodes.append({"name": n, **d})

        edges = []
        for u, v, k, d in graph.edges(keys=True, data=True):
            edges.append({"id": k, "subject": u, "object": v, **d})

        return {
            "version": "1.0",
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "total_nodes": len(nodes),
            "total_edges": len(edges),
            "nodes": nodes,
            "edges": edges,
        }

    async def import_json(self, data: Union[Dict[str, Any], str]) -> int:
        """Import knowledge graph nodes and edges from JSON dict or string."""
        if isinstance(data, str):
            payload = json.loads(data)
        else:
            payload = data

        nodes_data = payload.get("nodes", [])
        edges_data = payload.get("edges", [])
        imported_count = 0

        for n in nodes_data:
            await self.get_or_create_entity(
                name=n["name"],
                entity_type=n.get("entity_type", "concept"),
                aliases=n.get("aliases", []),
                properties=n.get("properties", {}),
            )
            imported_count += 1

        for e in edges_data:
            await self.add_relation(
                RelationEdgeCreate(
                    subject=e["subject"],
                    predicate=e.get("predicate", "related_to"),
                    object=e["object"],
                    confidence=float(e.get("confidence", 1.0)),
                    weight=float(e.get("weight", 1.0)),
                    status=MemoryStatus(e.get("status", MemoryStatus.ACTIVE.value)),
                )
            )
            imported_count += 1

        return imported_count

    async def export_graphml(self, filepath: str, active_only: bool = True) -> None:
        """Export graph to standard GraphML XML format."""
        graph = await self.to_networkx_graph(active_only=active_only)
        # Convert non-primitive node/edge attributes for GraphML compatibility
        g_export = nx.MultiDiGraph()
        for n, d in graph.nodes(data=True):
            clean_d = {}
            for k, v in d.items():
                if isinstance(v, (list, dict)):
                    clean_d[k] = json.dumps(v)
                elif v is not None:
                    clean_d[k] = str(v)
            g_export.add_node(n, **clean_d)

        for u, v, k, d in graph.edges(keys=True, data=True):
            clean_d = {}
            for ek, ev in d.items():
                if isinstance(ev, (list, dict)):
                    clean_d[ek] = json.dumps(ev)
                elif ev is not None:
                    clean_d[ek] = str(ev)
            g_export.add_edge(u, v, key=str(k), **clean_d)

        out_path = Path(filepath).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        nx.write_graphml(g_export, str(out_path))

    async def import_graphml(self, filepath: str) -> int:
        """Import GraphML file into the SQLite Knowledge Graph."""
        in_path = Path(filepath).resolve()
        if not in_path.exists():
            raise FileNotFoundError(f"GraphML file not found: {filepath}")

        g_imported = nx.read_graphml(str(in_path))
        imported_count = 0

        for n, d in g_imported.nodes(data=True):
            aliases = []
            if "aliases" in d:
                try:
                    aliases = json.loads(d["aliases"])
                except Exception:
                    pass
            properties = {}
            if "properties" in d:
                try:
                    properties = json.loads(d["properties"])
                except Exception:
                    pass

            await self.get_or_create_entity(
                name=str(n),
                entity_type=str(d.get("entity_type", "concept")),
                aliases=aliases,
                properties=properties,
            )
            imported_count += 1

        for u, v, d in g_imported.edges(data=True):
            await self.add_relation(
                RelationEdgeCreate(
                    subject=str(u),
                    predicate=str(d.get("predicate", "related_to")),
                    object=str(v),
                    confidence=float(d.get("confidence", 1.0)),
                    weight=float(d.get("weight", 1.0)),
                )
            )
            imported_count += 1

        return imported_count
