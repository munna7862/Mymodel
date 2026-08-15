"""Autonomous Thought Engine with bounded structured cycles, circuit breakers, and loop detection."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional, Sequence

from nova.memory.models import MemoryItem, MemoryItemCreate, MemoryType
from nova.memory.sqlite_store import SQLiteMemoryStore
from nova.memory.thought_models import (
    ThoughtConclusion,
    ThoughtCycleConfig,
    ThoughtEvidenceRef,
    ThoughtRecord,
    ThoughtStage,
    ThoughtStepResult,
    ThoughtTerminationReason,
)
from nova.model.provider import ModelProvider
from nova.model.schemas import GenerationRequest

logger = logging.getLogger("nova.agent.thought_engine")


class CancellationToken:
    """Thread-safe cooperative cancellation token for asynchronous operations."""

    def __init__(self) -> None:
        self._cancelled = False
        self._reason: Optional[str] = None

    @property
    def is_cancelled(self) -> bool:
        """Check if cancellation has been requested."""
        return self._cancelled

    @property
    def reason(self) -> Optional[str]:
        """Reason provided when cancelled."""
        return self._reason

    def cancel(self, reason: Optional[str] = "Operation cancelled by caller") -> None:
        """Signal cancellation."""
        self._cancelled = True
        self._reason = reason

    def check_cancelled(self) -> None:
        """Raise asyncio.CancelledError if cancellation has been requested."""
        if self._cancelled:
            raise asyncio.CancelledError(self._reason or "Operation cancelled")


class LoopDetector:
    """State fingerprinting detector to prevent recursive reasoning loops and stagnation."""

    def __init__(self, window_size: int = 3) -> None:
        self.window_size = window_size
        self._history: List[str] = []

    @staticmethod
    def compute_fingerprint(text: str) -> str:
        """Compute a normalized semantic hash for state comparison."""
        cleaned = " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split())
        return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()

    def check_and_record(self, text: str) -> bool:
        """Check if state text has occurred in recent history and record current state.

        Returns:
            True if a loop/repeated state is detected, False otherwise.
        """
        if not text.strip():
            return False
        fp = self.compute_fingerprint(text)
        if fp in self._history:
            return True
        self._history.append(fp)
        max_history = max(self.window_size * 2, 6)
        if len(self._history) > max_history:
            self._history.pop(0)
        return False

    def reset(self) -> None:
        """Reset state history."""
        self._history.clear()


class ThoughtEngine:
    """Autonomous Thought Engine orchestrating bounded cognitive cycles."""

    def __init__(
        self,
        provider: ModelProvider,
        memory_store: Optional[SQLiteMemoryStore] = None,
        default_config: Optional[ThoughtCycleConfig] = None,
    ) -> None:
        self._provider = provider
        self._memory_store = memory_store
        self._default_config = default_config or ThoughtCycleConfig()

    @property
    def provider(self) -> ModelProvider:
        """Access the underlying model provider."""
        return self._provider

    @property
    def memory_store(self) -> Optional[SQLiteMemoryStore]:
        """Access the attached persistent memory store."""
        return self._memory_store

    async def execute(
        self,
        seed_prompt: str,
        config: Optional[ThoughtCycleConfig] = None,
        cancellation_token: Optional[CancellationToken] = None,
        on_stage_callback: Optional[Callable[[ThoughtStepResult], Awaitable[None]]] = None,
    ) -> ThoughtRecord:
        """Execute a bounded autonomous thought exploration cycle.

        Args:
            seed_prompt: The initial unresolved question or cognitive topic.
            config: Optional runtime execution configuration and limits.
            cancellation_token: Optional cooperative cancellation token.
            on_stage_callback: Optional async callback invoked after every stage transition.

        Returns:
            Completed ThoughtRecord with structured conclusion, evidence, and execution trace.
        """
        cleaned_seed = seed_prompt.strip()
        if not cleaned_seed:
            raise ValueError("Seed prompt cannot be empty or whitespace only.")

        effective_config = config or self._default_config
        token = cancellation_token or CancellationToken()

        start_time = time.perf_counter()
        record = ThoughtRecord(
            seed_prompt=cleaned_seed,
            created_at=datetime.now(timezone.utc),
            termination_reason=ThoughtTerminationReason.CONCLUDED,
        )

        loop_detector = LoopDetector(window_size=effective_config.loop_detection_window)
        current_question = cleaned_seed
        accumulated_evidence: List[ThoughtEvidenceRef] = []

        try:
            # Enforce overall wall-clock timeout if configured
            if effective_config.timeout_seconds and effective_config.timeout_seconds > 0:
                await asyncio.wait_for(
                    self._run_cycles(
                        record=record,
                        seed_prompt=cleaned_seed,
                        config=effective_config,
                        token=token,
                        loop_detector=loop_detector,
                        accumulated_evidence=accumulated_evidence,
                        on_stage_callback=on_stage_callback,
                    ),
                    timeout=effective_config.timeout_seconds,
                )
            else:
                await self._run_cycles(
                    record=record,
                    seed_prompt=cleaned_seed,
                    config=effective_config,
                    token=token,
                    loop_detector=loop_detector,
                    accumulated_evidence=accumulated_evidence,
                    on_stage_callback=on_stage_callback,
                )

        except asyncio.TimeoutError:
            logger.warning("Thought engine execution timed out after %s seconds", effective_config.timeout_seconds)
            record.termination_reason = ThoughtTerminationReason.TIMEOUT
            if not record.conclusion:
                record.conclusion = self._generate_fallback_conclusion(
                    seed_prompt=cleaned_seed,
                    evidence=accumulated_evidence,
                    steps=record.steps,
                    reason="Execution timed out before convergence.",
                )
        except asyncio.CancelledError:
            logger.info("Thought engine execution cancelled")
            record.termination_reason = ThoughtTerminationReason.CANCELLED
            if not record.conclusion:
                record.conclusion = self._generate_fallback_conclusion(
                    seed_prompt=cleaned_seed,
                    evidence=accumulated_evidence,
                    steps=record.steps,
                    reason="Execution cancelled by caller.",
                )
        except Exception as ex:
            logger.error("Unexpected error in thought engine execution: %s", ex, exc_info=True)
            record.termination_reason = ThoughtTerminationReason.ERROR
            record.metadata["error"] = str(ex)
            if not record.conclusion:
                record.conclusion = self._generate_fallback_conclusion(
                    seed_prompt=cleaned_seed,
                    evidence=accumulated_evidence,
                    steps=record.steps,
                    reason=f"Execution encountered an error: {ex}",
                )

        # Finalize record metrics
        record.completed_at = datetime.now(timezone.utc)
        record.total_duration_ms = round((time.perf_counter() - start_time) * 1000.0, 2)
        record.evidence = accumulated_evidence

        # Persist structured conclusion if enabled and memory store is present
        if (
            effective_config.persist_conclusions
            and self._memory_store is not None
            and record.conclusion is not None
        ):
            await self._persist_conclusion(record)

        return record

    async def _run_cycles(
        self,
        record: ThoughtRecord,
        seed_prompt: str,
        config: ThoughtCycleConfig,
        token: CancellationToken,
        loop_detector: LoopDetector,
        accumulated_evidence: List[ThoughtEvidenceRef],
        on_stage_callback: Optional[Callable[[ThoughtStepResult], Awaitable[None]]],
    ) -> None:
        """Internal execution loop iterating through cognitive cycles."""
        current_focus_question = seed_prompt

        for cycle_idx in range(1, config.max_cycles + 1):
            token.check_cancelled()
            record.total_cycles = cycle_idx

            # 1. SEED / QUESTION STAGE
            seed_step = ThoughtStepResult(
                stage=ThoughtStage.SEED if cycle_idx == 1 else ThoughtStage.NEXT_QUESTION,
                cycle_index=cycle_idx,
                prompt=f"Focus Question for Cycle {cycle_idx}",
                output=current_focus_question,
                tokens_used=0,
                timing_ms=0.0,
            )
            record.steps.append(seed_step)
            if on_stage_callback:
                await on_stage_callback(seed_step)

            # 2. MEMORY RETRIEVAL STAGE
            retrieval_step = await self._execute_retrieval_stage(
                focus_question=current_focus_question,
                cycle_idx=cycle_idx,
                accumulated_evidence=accumulated_evidence,
            )
            record.steps.append(retrieval_step)
            if on_stage_callback:
                await on_stage_callback(retrieval_step)

            # 3. HYPOTHESIS STAGE
            hypothesis_step = await self._execute_model_stage(
                stage=ThoughtStage.HYPOTHESIS,
                cycle_idx=cycle_idx,
                prompt=(
                    f"Seed Question: {seed_prompt}\n"
                    f"Current Focus: {current_focus_question}\n"
                    f"Retrieved Evidence: {self._format_evidence(accumulated_evidence)}\n\n"
                    "Formulate a clear, direct, and structured hypothesis explaining or answering this focus question."
                ),
                config=config,
                token=token,
                record=record,
            )
            record.steps.append(hypothesis_step)
            if on_stage_callback:
                await on_stage_callback(hypothesis_step)

            # Loop / Repeated State Detection Check
            if loop_detector.check_and_record(hypothesis_step.output):
                logger.warning("Loop detector tripped on cycle %d: duplicate hypothesis detected", cycle_idx)
                record.termination_reason = ThoughtTerminationReason.LOOP_DETECTED
                record.conclusion = self._generate_fallback_conclusion(
                    seed_prompt=seed_prompt,
                    evidence=accumulated_evidence,
                    steps=record.steps,
                    reason="Repetitive reasoning loop detected across cycles.",
                )
                return

            if self._is_budget_exceeded(record, config):
                return

            # 4. SELF-CRITIQUE STAGE
            critique_step = await self._execute_model_stage(
                stage=ThoughtStage.SELF_CRITIQUE,
                cycle_idx=cycle_idx,
                prompt=(
                    f"Hypothesis: {hypothesis_step.output}\n"
                    f"Retrieved Evidence: {self._format_evidence(accumulated_evidence)}\n\n"
                    "Critique this hypothesis rigorously. Identify assumptions, potential flaws, lack of evidence, or edge cases."
                ),
                config=config,
                token=token,
                record=record,
            )
            record.steps.append(critique_step)
            if on_stage_callback:
                await on_stage_callback(critique_step)

            if self._is_budget_exceeded(record, config):
                return

            # 5. ALTERNATIVES STAGE
            alternatives_step = await self._execute_model_stage(
                stage=ThoughtStage.ALTERNATIVES,
                cycle_idx=cycle_idx,
                prompt=(
                    f"Primary Hypothesis: {hypothesis_step.output}\n"
                    f"Critique: {critique_step.output}\n\n"
                    "Propose plausible alternative explanations or contrasting viewpoints to consider."
                ),
                config=config,
                token=token,
                record=record,
            )
            record.steps.append(alternatives_step)
            if on_stage_callback:
                await on_stage_callback(alternatives_step)

            if self._is_budget_exceeded(record, config):
                return

            # 6. EVIDENCE ASSESSMENT STAGE
            assessment_step = await self._execute_model_stage(
                stage=ThoughtStage.EVIDENCE_ASSESSMENT,
                cycle_idx=cycle_idx,
                prompt=(
                    f"Primary Hypothesis: {hypothesis_step.output}\n"
                    f"Critique: {critique_step.output}\n"
                    f"Alternatives: {alternatives_step.output}\n"
                    f"Evidence: {self._format_evidence(accumulated_evidence)}\n\n"
                    "Synthesize the evidence. Estimate your confidence rating from 0.0 to 1.0. "
                    "Determine whether we have sufficient grounded certainty to conclude, or if an unresolved question remains."
                ),
                config=config,
                token=token,
                record=record,
            )
            record.steps.append(assessment_step)
            if on_stage_callback:
                await on_stage_callback(assessment_step)

            if self._is_budget_exceeded(record, config):
                return

            # 7. DECISION: CONCLUDE OR REFINE (NEXT_QUESTION)
            is_conclusive, confidence, conclusion_summary = self._evaluate_convergence(
                assessment_text=assessment_step.output,
                hypothesis_text=hypothesis_step.output,
                cycle_idx=cycle_idx,
                max_cycles=config.max_cycles,
            )

            if is_conclusive or cycle_idx == config.max_cycles:
                # Conclude session
                conclusion = ThoughtConclusion(
                    summary=conclusion_summary,
                    confidence=confidence,
                    evidence_refs=list(accumulated_evidence),
                    unresolved_questions=[],
                    metadata={"concluded_in_cycle": cycle_idx},
                )
                record.conclusion = conclusion
                record.termination_reason = (
                    ThoughtTerminationReason.CONCLUDED
                    if is_conclusive
                    else ThoughtTerminationReason.MAX_CYCLES_EXCEEDED
                )

                conclusion_step = ThoughtStepResult(
                    stage=ThoughtStage.CONCLUSION,
                    cycle_index=cycle_idx,
                    prompt="Final Structured Synthesis",
                    output=conclusion_summary,
                    tokens_used=0,
                    timing_ms=0.0,
                )
                record.steps.append(conclusion_step)
                if on_stage_callback:
                    await on_stage_callback(conclusion_step)
                return

            else:
                # Derive next sub-question for subsequent cycle
                next_q_step = await self._execute_model_stage(
                    stage=ThoughtStage.NEXT_QUESTION,
                    cycle_idx=cycle_idx,
                    prompt=(
                        f"Current State: {assessment_step.output}\n\n"
                        "What is the single most critical unresolved question that needs exploration in the next cycle?"
                    ),
                    config=config,
                    token=token,
                    record=record,
                )
                current_focus_question = next_q_step.output.strip()
                record.steps.append(next_q_step)
                if on_stage_callback:
                    await on_stage_callback(next_q_step)

                if self._is_budget_exceeded(record, config):
                    return

    async def _execute_model_stage(
        self,
        stage: ThoughtStage,
        cycle_idx: int,
        prompt: str,
        config: ThoughtCycleConfig,
        token: CancellationToken,
        record: ThoughtRecord,
    ) -> ThoughtStepResult:
        """Execute a single model generation step and track token accounting."""
        token.check_cancelled()
        step_start = time.perf_counter()

        req = GenerationRequest(
            prompt=prompt,
            system="You are Nova's internal structured thought reasoning engine. Output clear, concise, objective reasoning.",
            temperature=config.temperature,
            top_p=config.top_p,
            model_name=config.model_name,
            max_tokens=min(1024, max(256, config.max_generated_tokens - record.total_tokens_used)),
        )

        res = await self._provider.generate(req)
        token.check_cancelled()

        tokens_consumed = res.usage.total_tokens if res.usage and res.usage.total_tokens > 0 else len(res.text.split())
        record.total_tokens_used += tokens_consumed
        step_duration_ms = round((time.perf_counter() - step_start) * 1000.0, 2)

        return ThoughtStepResult(
            stage=stage,
            cycle_index=cycle_idx,
            prompt=prompt,
            output=res.text.strip(),
            tokens_used=tokens_consumed,
            timing_ms=step_duration_ms,
            raw_scratchpad=f"[Internal CoT Step {stage.value}] {res.text}",
            metadata={"model": res.model_name},
        )

    async def _execute_retrieval_stage(
        self,
        focus_question: str,
        cycle_idx: int,
        accumulated_evidence: List[ThoughtEvidenceRef],
    ) -> ThoughtStepResult:
        """Perform memory store retrieval to gather supporting evidence."""
        step_start = time.perf_counter()
        retrieved_count = 0

        if self._memory_store is not None:
            try:
                # Extract significant keywords for search
                keywords = [w for w in re.sub(r"[^\w\s]", "", focus_question).split() if len(w) > 3]
                found_memories: List[MemoryItem] = []
                for kw in keywords[:3]:
                    res = await self._memory_store.query(search_query=kw, limit=5)
                    found_memories.extend(res)

                if not found_memories:
                    found_memories = await self._memory_store.query(limit=5)

                for mem in found_memories:
                    # Deduplicate evidence
                    if not any(e.memory_id == mem.id for e in accumulated_evidence):
                        evidence_ref = ThoughtEvidenceRef(
                            memory_id=mem.id,
                            source=mem.source_type or "memory_store",
                            content=mem.content,
                            relevance_score=mem.importance,
                            verified=mem.confidence >= 0.8,
                        )
                        accumulated_evidence.append(evidence_ref)
                        retrieved_count += 1
            except Exception as ex:
                logger.warning("Retrieval stage encountered non-fatal error: %s", ex)

        step_duration_ms = round((time.perf_counter() - step_start) * 1000.0, 2)
        return ThoughtStepResult(
            stage=ThoughtStage.RETRIEVAL,
            cycle_index=cycle_idx,
            prompt=f"Retrieve memories for: {focus_question}",
            output=f"Retrieved {retrieved_count} new evidence items. Total collected: {len(accumulated_evidence)}",
            tokens_used=0,
            timing_ms=step_duration_ms,
            metadata={"new_evidence_count": retrieved_count},
        )

    def _is_budget_exceeded(self, record: ThoughtRecord, config: ThoughtCycleConfig) -> bool:
        """Check if global token budget ceiling has been reached."""
        if record.total_tokens_used >= config.max_generated_tokens:
            logger.warning(
                "Thought engine token budget exceeded (%d / %d tokens)",
                record.total_tokens_used,
                config.max_generated_tokens,
            )
            record.termination_reason = ThoughtTerminationReason.TOKEN_BUDGET_EXCEEDED
            record.conclusion = self._generate_fallback_conclusion(
                seed_prompt=record.seed_prompt,
                evidence=record.evidence,
                steps=record.steps,
                reason="Token budget ceiling reached.",
            )
            return True
        return False

    def _format_evidence(self, evidence: List[ThoughtEvidenceRef]) -> str:
        """Format evidence list into clean prompt context."""
        if not evidence:
            return "No prior grounded memory evidence found."
        return "\n".join(f"- [{e.source}] {e.content}" for e in evidence[:10])

    def _evaluate_convergence(
        self,
        assessment_text: str,
        hypothesis_text: str,
        cycle_idx: int,
        max_cycles: int,
    ) -> tuple[bool, float, str]:
        """Evaluate whether the assessment has converged with high confidence."""
        # Flexible parser for confidence rating and conclusion synthesis
        confidence_match = re.search(
            r"confidence(?:\s*(?:is|score|rating|level))?[:\s]+(0\.\d+|1\.0|\d+%)",
            assessment_text,
            re.IGNORECASE,
        )
        confidence = 0.50
        if confidence_match:
            val_str = confidence_match.group(1).rstrip("%")
            try:
                val = float(val_str)
                confidence = val / 100.0 if val > 1.0 else val
            except ValueError:
                confidence = 0.50
        elif "conclusive" in assessment_text.lower() or "proven" in assessment_text.lower() or "definitive" in assessment_text.lower():
            confidence = 0.85

        is_conclusive = (confidence >= 0.75)
        summary = hypothesis_text if len(hypothesis_text) < 500 else hypothesis_text[:500] + "..."
        return is_conclusive, confidence, summary

    def _generate_fallback_conclusion(
        self,
        seed_prompt: str,
        evidence: List[ThoughtEvidenceRef],
        steps: List[ThoughtStepResult],
        reason: str,
    ) -> ThoughtConclusion:
        """Synthesize best-effort conclusion when termination occurs before normal convergence."""
        latest_hypothesis = ""
        for s in reversed(steps):
            if s.stage == ThoughtStage.HYPOTHESIS and s.output:
                latest_hypothesis = s.output
                break

        summary = latest_hypothesis or f"Exploration terminated for: {seed_prompt}. ({reason})"
        return ThoughtConclusion(
            summary=summary,
            confidence=0.5,
            evidence_refs=list(evidence),
            unresolved_questions=[f"Unresolved due to: {reason}"],
            metadata={"fallback_reason": reason},
        )

    async def _persist_conclusion(self, record: ThoughtRecord) -> None:
        """Save structured conclusion to SQLite memory store without raw scratchpad traces."""
        if not self._memory_store or not record.conclusion:
            return

        try:
            mem_create = MemoryItemCreate(
                content=f"Thought Conclusion: {record.conclusion.summary}",
                type=MemoryType.REFLECTION.value,
                importance=min(1.0, max(0.1, record.conclusion.confidence)),
                confidence=record.conclusion.confidence,
                provenance={
                    "thought_record_id": record.id,
                    "seed_prompt": record.seed_prompt,
                    "total_cycles": record.total_cycles,
                    "evidence_count": len(record.evidence),
                    "termination_reason": record.termination_reason.value,
                },
                source_type="thought_engine",
                source_id=record.id,
                is_simulation=False,
            )
            await self._memory_store.create(mem_create)
            logger.info("Persisted thought conclusion memory item for session %s", record.id)
        except Exception as ex:
            logger.warning("Failed to persist thought conclusion to memory store: %s", ex)
