"""Truth Maintenance System (TMS) and Automated Belief Revision for Project NOVA.

Detects factual contradictions, manages confidence/recency belief revisions,
and cascades deprecation to memories, knowledge graph relations, and hypothesis queues.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from enum import Enum
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple, Union
from uuid import uuid4

from pydantic import BaseModel, Field

from nova.memory.knowledge_graph import KnowledgeGraphStore
from nova.memory.models import (
    ExtractedTriplet,
    MemoryStatus,
    RelationEdge,
    RelationEdgeCreate,
)
from nova.metacognition.error_journal import ErrorCause, ErrorJournal, ErrorJournalEntry, ErrorRecord, ErrorSeverity

if TYPE_CHECKING:
    from nova.learning.hypothesis_queue import HypothesisQueue

logger = logging.getLogger("nova.memory.truth_maintenance")


class ConflictType(str, Enum):
    """Classification of detected factual contradiction."""

    FUNCTIONAL_VALUE_CONFLICT = "FUNCTIONAL_VALUE_CONFLICT"
    DIRECT_NEGATION = "DIRECT_NEGATION"
    TEMPORAL_SUPERSEDING = "TEMPORAL_SUPERSEDING"
    CONFIDENCE_OVERRIDE = "CONFIDENCE_OVERRIDE"
    MUTUALLY_EXCLUSIVE = "MUTUALLY_EXCLUSIVE"


class RevisionActionType(str, Enum):
    """Action taken during belief revision."""

    SUPERSEDE_EXISTING = "SUPERSEDE_EXISTING"
    REJECT_INCOMING = "REJECT_INCOMING"
    MAINTAIN_COMPETING = "MAINTAIN_COMPETING"
    UPDATE_CONFIDENCE = "UPDATE_CONFIDENCE"


class BeliefConflict(BaseModel):
    """Structure encapsulating a detected contradiction between existing and incoming beliefs."""

    conflict_id: str = Field(default_factory=lambda: f"conflict-{uuid4().hex[:8]}")
    conflict_type: ConflictType = Field(..., description="Type of contradiction.")
    existing_relation: RelationEdge = Field(..., description="Active existing knowledge graph edge.")
    incoming_triplet: ExtractedTriplet = Field(..., description="Incoming candidate fact.")
    confidence_delta: float = Field(..., description="Incoming confidence minus existing confidence.")
    recommended_action: RevisionActionType = Field(..., description="Computed revision action.")
    explanation: str = Field(..., description="Human-readable justification for the revision.")


class RevisionLogEntry(BaseModel):
    """Structured audit trail record for belief revision events."""

    revision_id: str = Field(default_factory=lambda: f"rev-{uuid4().hex[:8]}")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    conflict_type: ConflictType
    action: RevisionActionType
    superseded_relation_id: Optional[str] = None
    active_relation_id: Optional[str] = None
    subject: str
    predicate: str
    old_object: Optional[str] = None
    new_object: Optional[str] = None
    confidence_before: float
    confidence_after: float
    reason: str


class ContradictionDetector:
    """Identifies factual inconsistencies and functional relation violations."""

    # Functional predicates where a subject entity should only point to a single active object
    FUNCTIONAL_PREDICATES = {
        "capital_of",
        "president_of",
        "prime_minister_of",
        "ceo_of",
        "headquarters_of",
        "birth_place",
        "born_in",
        "died_in",
        "spouse_of",
        "current_version",
        "status_of",
        "author_of_primary",
    }

    # Direct antonym or negation pairs
    NEGATION_PAIRS = {
        ("supports", "opposes"),
        ("opposes", "supports"),
        ("is_alive", "is_deceased"),
        ("is_deceased", "is_alive"),
        ("enabled", "disabled"),
        ("disabled", "enabled"),
        ("causes", "prevents"),
        ("prevents", "causes"),
    }

    @classmethod
    def is_functional(cls, predicate: str) -> bool:
        """Check if predicate enforces single-valued target."""
        clean = predicate.strip().lower()
        return clean in cls.FUNCTIONAL_PREDICATES

    @classmethod
    def are_negations(cls, pred1: str, pred2: str) -> bool:
        """Check if two predicates are mutually exclusive antonyms."""
        p1, p2 = pred1.strip().lower(), pred2.strip().lower()
        return (p1, p2) in cls.NEGATION_PAIRS

    @classmethod
    def detect_conflict(
        cls,
        existing_rel: RelationEdge,
        incoming: ExtractedTriplet,
    ) -> Optional[BeliefConflict]:
        """Evaluate if an incoming triplet contradicts an active existing relation."""
        sub_match = (
            existing_rel.subject_name.lower() == incoming.subject.lower()
            or existing_rel.subject_id == incoming.subject.lower()
        )
        obj_match = (
            existing_rel.object_name.lower() == incoming.object.lower()
            or existing_rel.object_id == incoming.object.lower()
        )

        pred_existing = existing_rel.predicate.lower()
        pred_incoming = incoming.predicate.lower()
        conf_delta = incoming.confidence - existing_rel.confidence

        # Case 1: Same functional predicate with conflicting subject or object
        if pred_existing == pred_incoming and cls.is_functional(pred_existing):
            is_conflict = (sub_match and not obj_match) or (obj_match and not sub_match)
            if is_conflict:
                # Factual clash on single-valued property
                if conf_delta > 0.05 or (
                    incoming.valid_from and (not existing_rel.valid_from or incoming.valid_from > existing_rel.valid_from)
                ):
                    action = RevisionActionType.SUPERSEDE_EXISTING
                    reason = f"Incoming evidence for '{incoming.subject} {incoming.predicate} {incoming.object}' has higher confidence ({incoming.confidence:.2f} vs {existing_rel.confidence:.2f}) or newer temporal validity."
                elif conf_delta < -0.05:
                    action = RevisionActionType.REJECT_INCOMING
                    reason = f"Existing belief '{existing_rel.subject_name} {existing_rel.predicate} {existing_rel.object_name}' has higher confidence ({existing_rel.confidence:.2f} vs {incoming.confidence:.2f})."
                else:
                    action = RevisionActionType.MAINTAIN_COMPETING
                    reason = f"Equally plausible conflicting claims detected between '{existing_rel.subject_name}/{existing_rel.object_name}' and '{incoming.subject}/{incoming.object}'."

                return BeliefConflict(
                    conflict_type=ConflictType.FUNCTIONAL_VALUE_CONFLICT,
                    existing_relation=existing_rel,
                    incoming_triplet=incoming,
                    confidence_delta=conf_delta,
                    recommended_action=action,
                    explanation=reason,
                )

        # Case 2: Mutually exclusive / negation predicates with same object or subject
        if cls.are_negations(pred_existing, pred_incoming):
            if (sub_match and obj_match) or (obj_match and existing_rel.subject_name.lower() == incoming.subject.lower()):
                if conf_delta > 0.0:
                    action = RevisionActionType.SUPERSEDE_EXISTING
                    reason = f"Negation predicate '{incoming.predicate}' overrides prior '{existing_rel.predicate}'."
                else:
                    action = RevisionActionType.REJECT_INCOMING
                    reason = f"Prior belief with '{existing_rel.predicate}' has stronger confidence."

                return BeliefConflict(
                    conflict_type=ConflictType.DIRECT_NEGATION,
                    existing_relation=existing_rel,
                    incoming_triplet=incoming,
                    confidence_delta=conf_delta,
                    recommended_action=action,
                    explanation=reason,
                )

        # Case 3: Explicit 'supersedes' predicate
        if pred_incoming == "supersedes":
            if (
                existing_rel.object_name.lower() == incoming.object.lower()
                or existing_rel.subject_name.lower() == incoming.object.lower()
                or existing_rel.predicate.lower() == incoming.object.lower()
            ):
                return BeliefConflict(
                    conflict_type=ConflictType.TEMPORAL_SUPERSEDING,
                    existing_relation=existing_rel,
                    incoming_triplet=incoming,
                    confidence_delta=conf_delta,
                    recommended_action=RevisionActionType.SUPERSEDE_EXISTING,
                    explanation=f"Explicit superseding assertion from '{incoming.subject}'.",
                )

        return None


class TruthMaintenanceEngine:
    """Truth Maintenance System executing belief revision cascades and conflict resolution."""

    def __init__(
        self,
        kg_store: KnowledgeGraphStore,
        error_journal: Optional[ErrorJournal] = None,
        hypothesis_queue: Optional[HypothesisQueue] = None,
    ) -> None:
        """Initialize Truth Maintenance Engine.

        Args:
            kg_store: Authoritative Knowledge Graph store.
            error_journal: Optional metacognitive error journal for revision logging.
            hypothesis_queue: Optional hypothesis verification queue for re-evaluation triggers.
        """
        self.kg_store = kg_store
        self.error_journal = error_journal
        self.hypothesis_queue = hypothesis_queue
        self._revision_logs: list[RevisionLogEntry] = []

    @property
    def revision_logs(self) -> list[RevisionLogEntry]:
        """Return history of executed belief revisions."""
        return list(self._revision_logs)

    async def ingest_triplet(
        self,
        triplet: ExtractedTriplet,
        auto_resolve: bool = True,
    ) -> Tuple[Optional[RelationEdge], Optional[BeliefConflict]]:
        """Process incoming triplet, audit against existing graph, and resolve contradictions."""
        # 1. Query relevant existing relations
        if ContradictionDetector.is_functional(triplet.predicate):
            sub_rels = await self.kg_store.find_relations(
                subject=triplet.subject,
                predicate=triplet.predicate,
                active_only=True,
                limit=50,
            )
            obj_rels = await self.kg_store.find_relations(
                object_=triplet.object,
                predicate=triplet.predicate,
                active_only=True,
                limit=50,
            )
            existing_relations = list({r.id: r for r in (sub_rels + obj_rels)}.values())
        else:
            existing_relations = await self.kg_store.find_relations(
                subject=triplet.subject,
                active_only=True,
                limit=50,
            )

        detected_conflict: Optional[BeliefConflict] = None

        for existing_rel in existing_relations:
            conflict = ContradictionDetector.detect_conflict(existing_rel, triplet)
            if conflict:
                detected_conflict = conflict
                break

        if not detected_conflict:
            # Clean insertion: no conflict detected
            created_edge = await self.kg_store.add_relation(
                RelationEdgeCreate(
                    subject=triplet.subject,
                    predicate=triplet.predicate,
                    object=triplet.object,
                    confidence=triplet.confidence,
                    valid_from=triplet.valid_from,
                    valid_until=triplet.valid_until,
                    status=MemoryStatus.ACTIVE,
                    provenance=triplet.metadata,
                )
            )
            return created_edge, None

        if not auto_resolve:
            return None, detected_conflict

        # 2. Execute automated belief revision based on conflict recommendation
        if detected_conflict.recommended_action == RevisionActionType.SUPERSEDE_EXISTING:
            # Deprecate older relation
            await self.kg_store.update_relation_status(
                relation_id=detected_conflict.existing_relation.id,
                status=MemoryStatus.SUPERSEDED,
                is_active=False,
            )

            # Insert new active relation
            new_rel = await self.kg_store.add_relation(
                RelationEdgeCreate(
                    subject=triplet.subject,
                    predicate=triplet.predicate,
                    object=triplet.object,
                    confidence=triplet.confidence,
                    valid_from=triplet.valid_from,
                    valid_until=triplet.valid_until,
                    status=MemoryStatus.ACTIVE,
                    provenance=triplet.metadata,
                )
            )

            # Record revision log
            log_entry = RevisionLogEntry(
                conflict_type=detected_conflict.conflict_type,
                action=RevisionActionType.SUPERSEDE_EXISTING,
                superseded_relation_id=detected_conflict.existing_relation.id,
                active_relation_id=new_rel.id,
                subject=triplet.subject,
                predicate=triplet.predicate,
                old_object=detected_conflict.existing_relation.object_name,
                new_object=triplet.object,
                confidence_before=detected_conflict.existing_relation.confidence,
                confidence_after=triplet.confidence,
                reason=detected_conflict.explanation,
            )
            self._revision_logs.append(log_entry)

            # Log to ErrorJournal
            if self.error_journal:
                try:
                    entry = ErrorJournalEntry(
                        context=f"Belief revision: '{triplet.subject} {triplet.predicate}' updated from '{detected_conflict.existing_relation.object_name}' to '{triplet.object}'",
                        wrong_answer=f"Old belief: {detected_conflict.existing_relation.object_name} (conf: {detected_conflict.existing_relation.confidence:.2f})",
                        corrected_answer=f"New belief: {triplet.object} (conf: {triplet.confidence:.2f})",
                        cause=ErrorCause.OUTDATED_KNOWLEDGE,
                        severity=ErrorSeverity.MEDIUM,
                        metadata={"superseded_relation_id": detected_conflict.existing_relation.id, "new_relation_id": new_rel.id},
                    )
                    self.error_journal.add_entry(entry)
                except Exception as e:
                    logger.debug("Failed to record error journal entry during belief revision: %s", e)

            # Trigger hypothesis queue re-evaluation
            if self.hypothesis_queue:
                await self._reevaluate_hypotheses(triplet.subject, detected_conflict.existing_relation.object_name)

            return new_rel, detected_conflict

        elif detected_conflict.recommended_action == RevisionActionType.REJECT_INCOMING:
            # Record contradicted attempt
            contra_rel = await self.kg_store.add_relation(
                RelationEdgeCreate(
                    subject=triplet.subject,
                    predicate=triplet.predicate,
                    object=triplet.object,
                    confidence=triplet.confidence,
                    valid_from=triplet.valid_from,
                    valid_until=triplet.valid_until,
                    status=MemoryStatus.CONTRADICTED,
                    provenance=triplet.metadata,
                )
            )
            # Deactivate immediately
            await self.kg_store.update_relation_status(contra_rel.id, status=MemoryStatus.CONTRADICTED, is_active=False)

            log_entry = RevisionLogEntry(
                conflict_type=detected_conflict.conflict_type,
                action=RevisionActionType.REJECT_INCOMING,
                superseded_relation_id=contra_rel.id,
                active_relation_id=detected_conflict.existing_relation.id,
                subject=triplet.subject,
                predicate=triplet.predicate,
                old_object=triplet.object,
                new_object=detected_conflict.existing_relation.object_name,
                confidence_before=triplet.confidence,
                confidence_after=detected_conflict.existing_relation.confidence,
                reason=detected_conflict.explanation,
            )
            self._revision_logs.append(log_entry)
            return None, detected_conflict

        else:
            # Maintain competing hypotheses
            created = await self.kg_store.add_relation(
                RelationEdgeCreate(
                    subject=triplet.subject,
                    predicate=triplet.predicate,
                    object=triplet.object,
                    confidence=triplet.confidence,
                    status=MemoryStatus.ACTIVE,
                    provenance=triplet.metadata,
                )
            )
            return created, detected_conflict

    async def ingest_triplets_batch(
        self,
        triplets: Sequence[ExtractedTriplet],
        auto_resolve: bool = True,
    ) -> List[Tuple[Optional[RelationEdge], Optional[BeliefConflict]]]:
        """Process batch of triplets sequentially through the Truth Maintenance System."""
        results = []
        for t in triplets:
            res = await self.ingest_triplet(t, auto_resolve=auto_resolve)
            results.append(res)
        return results

    async def reconcile_all(self, dry_run: bool = False) -> list[BeliefConflict]:
        """Perform full knowledge graph audit and resolve existing dormant contradictions."""
        # Find all functional relations and check for multi-target anomalies
        conflicts: list[BeliefConflict] = []

        for func_pred in ContradictionDetector.FUNCTIONAL_PREDICATES:
            relations = await self.kg_store.find_relations(
                predicate=func_pred,
                active_only=True,
                limit=500,
            )
            # Group by subject
            by_subject: Dict[str, list[RelationEdge]] = {}
            for r in relations:
                canon_sub = self.kg_store.normalize_name(r.subject_name)
                by_subject.setdefault(canon_sub, []).append(r)

            for sub, rels in by_subject.items():
                if len(rels) > 1:
                    # Sort by confidence descending, then created_at descending
                    sorted_rels = sorted(rels, key=lambda x: (x.confidence, x.created_at), reverse=True)
                    winner = sorted_rels[0]

                    for loser in sorted_rels[1:]:
                        if loser.object_name.lower() != winner.object_name.lower():
                            conflict = BeliefConflict(
                                conflict_type=ConflictType.FUNCTIONAL_VALUE_CONFLICT,
                                existing_relation=loser,
                                incoming_triplet=ExtractedTriplet(
                                    subject=winner.subject_name,
                                    predicate=winner.predicate,
                                    object=winner.object_name,
                                    confidence=winner.confidence,
                                ),
                                confidence_delta=winner.confidence - loser.confidence,
                                recommended_action=RevisionActionType.SUPERSEDE_EXISTING,
                                explanation=f"Audit reconciliation: '{winner.subject_name} {winner.predicate} {winner.object_name}' (conf: {winner.confidence:.2f}) supersedes '{loser.object_name}' (conf: {loser.confidence:.2f}).",
                            )
                            conflicts.append(conflict)

                            if not dry_run:
                                await self.kg_store.update_relation_status(
                                    relation_id=loser.id,
                                    status=MemoryStatus.SUPERSEDED,
                                    is_active=False,
                                )
                                self._revision_logs.append(
                                    RevisionLogEntry(
                                        conflict_type=ConflictType.FUNCTIONAL_VALUE_CONFLICT,
                                        action=RevisionActionType.SUPERSEDE_EXISTING,
                                        superseded_relation_id=loser.id,
                                        active_relation_id=winner.id,
                                        subject=winner.subject_name,
                                        predicate=winner.predicate,
                                        old_object=loser.object_name,
                                        new_object=winner.object_name,
                                        confidence_before=loser.confidence,
                                        confidence_after=winner.confidence,
                                        reason=conflict.explanation,
                                    )
                                )

        return conflicts

    async def _reevaluate_hypotheses(self, subject: str, old_object: str) -> None:
        """Trigger re-evaluation of queued hypotheses referencing the superseded belief."""
        if not self.hypothesis_queue:
            return

        try:
            from nova.learning.hypothesis_queue import QueueStatus
            # Query pending or in-verification hypotheses
            items = self.hypothesis_queue.list_items()
            for item in items:
                statement = item.hypothesis.statement.lower()
                if subject.lower() in statement and old_object.lower() in statement:
                    logger.info(
                        "Re-evaluating hypothesis %s due to superseded belief '%s %s'",
                        item.item_id,
                        subject,
                        old_object,
                    )
                    # Mark status or append note
                    item.status = QueueStatus.PENDING
        except Exception as e:
            logger.debug("Hypothesis re-evaluation failed: %s", e)
