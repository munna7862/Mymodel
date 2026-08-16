# Project NOVA 2.0: Master Sprints Index

This directory contains the detailed, granular Sprint Plans for executing **Project NOVA 2.0** under the Multi-Agent Agile Development Framework.

This index is aligned with the latest **Phase 0–12 architecture** and the revised Sprint 00–19 implementation plans.

---

## Architecture Flow

```text
Phase 0  → Local Model + Hardware Baseline
   ↓
Phase 1  → Agent Core + Identity + Local API
   ↓
Phase 2  → Persistent Hybrid Memory
   ↓
Phase 3  → Learning + Verification + Error Journal
   ↓
Phase 4  → Autonomous Thought + Self-Criticism
   ↓
Phase 5  → Dreams + Isolated Simulation
   ↓
Phase 6  → Sequential Cognitive Roles
   ↓
Phase 7  → Training Dataset Curation + Protected Evaluation Split
   ↓
Phase 8  → QLoRA Candidate Training
   ↓
Phase 9  → Idle Resource Governor + Autonomous Candidate Training
   ↓
Phase 10 → Evaluation + Promotion + Rollback
   ↓
Phase 11 → Controlled Self-Improvement
   ↓
Phase 12 → Capability-Based Tools + Future Embodiment Interfaces
```

## Master Sprint Directory & Phase Mapping

| Sprint | Phase | Focus | Key Deliverables |
|---|---|---|---|
| 00 | 0 | Environment & Local Inference Baseline | Environment diagnostics, Ollama/Dolphin 3B health check, repeated TTFT/throughput/VRAM/temperature/RAM benchmark |
| 01 | 1 | ModelProvider Abstraction | `ModelProvider`, `OllamaProvider`, streaming/retry/error handling, mock provider, separate future embedding interface |
| 02 | 1 | Identity & FastAPI | `identity.yaml`, `IdentityManager`, `NovaAgent`, REST/WebSocket API, health/status |
| 03 | 2 | SQLite Memory | Authoritative memory schema, provenance, lifecycle/versioning, async CRUD and migrations |
| 04 | 2 | Vector Retrieval | CPU embeddings, rebuildable vector index, SQLite synchronization/outbox, configurable retrieval and context budgeting |
| 05 | 3 | Experience & Verification | Atomic claims, provenance, confidence/evidence separation, verification state machine |
| 06 | 3 | Contradiction & Errors | Contradiction detection, preserved history, Error Journal, prevention candidates |
| 07 | 4 | Autonomous Thought | Bounded thought cycles, evidence references, next-question generation, token/time/cycle limits |
| 08 | 4 | Self-Criticism | Critic, alternatives, unsupported-claim detection, confidence adjustment, refinement |
| 09 | 5 | Dream & Simulation | Bounded simulations, explicit simulation metadata, database/retrieval isolation |
| 10 | 5 | Dream Reflection | Hypothesis extraction and routing into verification/research |
| 11 | 6 | Cognitive Roles | Researcher, Critic, Simulator, Verifier, structured sequential handoffs |
| 12 | 7 | Dataset Curation | Provenance, quality gates, PII/secrets filtering, deduplication, synthetic cap, protected splits |
| 13 | 8 | QLoRA Training | HF training model, NF4 QLoRA, conservative 6 GB configuration, checkpoints, adapter registry |
| 14 | 9 | Idle Governor | Windows idle detection, AC/battery policy, GPU/RAM/temperature telemetry, hysteresis |
| 15 | 9 | Autonomous Training | Resource-aware scheduler, job priorities, checkpoint-boundary cancellation, recovery, candidate-only training |
| 16 | 10 | Evaluation | Protected benchmark, per-dimension scoring, hard-fail checks, hardware regression metrics |
| 17 | 10 | Registry & Promotion | Immutable champion reference, candidate registry, canary/shadow validation, promotion pointer, rollback |
| 18 | 11 | Self-Improvement | Proposal engine, prompt/retrieval experiments, isolated code candidates, protected evaluation, approval tiers |
| 19 | 12 | Tools & Embodiment | Default-deny capabilities, filesystem/test/shell tools, optional network tools, audit logging, future interfaces |
| 20 | 13 | Orchestrator & Missions | Unified orchestrator, research missions, telemetry streaming, CLI suite, backup/restore |
| 21 | 14 | Web Ingestion & Cleansing | Asynchronous web crawler, boilerplate cleaner, prompt-injection defense, SQLite knowledge indexing |
| 22 | 14 | Web Q&A & QLoRA Fine-Tuning | Instruction pair synthesizer, mixture governor, 4-bit QLoRA web training, unified CLI workflow |
| 23 | 15 | Autonomous Web Search & Citations | Multi-engine search provider (DuckDuckGo/SearXNG), recursive citation crawler, research dossier engine |
| 24 | 16 | Knowledge Graph & Belief Revision | SQLite relational triplet store, NetworkX query engine, Truth Maintenance System, conflict resolution |
| 25 | 17 | Ollama Hot-Reload & DPO Alignment | Zero-downtime Ollama hot-reloader, 4-bit DPO preference fine-tuning, live canary latency/loss rollback |
| 26 | 18 | Autonomous ReAct Tool Planner | Multi-step dynamic ReAct task planner, tool execution DAG, intermediate validation, workspace rollback |
| 27 | 19 | Modern Web GUI Dashboard | SPA web dashboard (HTML5/CSS3/JS), live cognitive WebSocket stream, interactive 2D graph, telemetry |

## Sprint Plan Files

```text
sprint_00_phase_0_inference_benchmark.md
sprint_01_phase_1_model_provider_abstraction.md
sprint_02_phase_1_identity_and_fastapi_server.md
sprint_03_phase_2_sqlite_memory_engine.md
sprint_04_phase_2_vector_retrieval_and_consolidation.md
sprint_05_phase_3_experience_extraction_and_confidence.md
sprint_06_phase_3_contradiction_and_error_journal.md
sprint_07_phase_4_autonomous_thought_engine.md
sprint_08_phase_4_self_criticism_and_refinement.md
sprint_09_phase_5_dream_engine_and_simulation_tagging.md
sprint_10_phase_5_dream_reflection_and_consolidation.md
sprint_11_phase_6_sequential_multi_agent_system.md
sprint_12_phase_7_dataset_curator_and_quality_gate.md
sprint_13_phase_8_qlora_training_pipeline.md
sprint_14_phase_9_idle_detection_and_resource_governor.md
sprint_15_phase_9_autonomous_training_loop.md
sprint_16_phase_10_evaluation_benchmark_suite.md
sprint_17_phase_10_model_registry_promotion_rollback.md
sprint_18_phase_11_controlled_self_improvement.md
sprint_19_phase_12_sandboxed_tools_and_embodiment.md
sprint_20_phase_13_orchestrator_and_dashboard.md
sprint_21_phase_14_web_ingestion_and_cleansing.md
sprint_22_phase_14_web_qa_synthesis_and_qlora_training.md
sprint_23_phase_15_autonomous_web_search_and_citation_graph.md
sprint_24_phase_16_knowledge_graph_and_belief_revision.md
sprint_25_phase_17_ollama_hot_reloading_and_dpo_alignment.md
sprint_26_phase_18_autonomous_react_tool_planner_and_dag.md
sprint_27_phase_19_modern_web_gui_dashboard_and_telemetry.md
```

## Model Strategy

### Local inference

```text
Ollama
  ↓
Dolphin3.0-Qwen2.5-3b
```

Phase 0 establishes the actual hardware performance envelope. Do not treat an arbitrary tokens/sec or VRAM value as a universal acceptance threshold.

### Fine-tuning

```text
Hugging Face Dolphin3.0-Qwen2.5-3b
  ↓
4-bit NF4
  ↓
QLoRA
  ↓
Candidate Adapter
  ↓
Protected Evaluation
  ↓
Promote / Reject
```

**Never train directly from the Ollama GGUF runtime artifact.**

## Cross-Phase Engineering Rules

1. Phase N must pass its acceptance gate before Phase N+1 begins.
2. Every sprint must contain executable tests.
3. Hardware constraints are measured on the target machine before becoming hard regression thresholds.
4. SQLite is the authoritative persistent memory store.
5. Vector indexes are rebuildable from SQLite.
6. Every persistent learning artifact has provenance.
7. Confidence is not equivalent to truth.
8. Unverified model output cannot silently become verified knowledge.
9. Simulation/dream records are explicitly isolated from factual retrieval.
10. Synthetic training data has a configurable hard cap.
11. Protected evaluation/test data must never enter autonomous training.
12. The champion model is immutable while candidates are being trained.
13. Only Phase 10 can promote a candidate to champion.
14. Every autonomous change is versioned, auditable and reversible.
15. User interaction always has higher priority than background work.
16. Autonomous loops have token, time and iteration budgets.
17. Security-critical controls cannot be autonomously modified.
18. Capability-based permissions are preferred over command-blocklist-only security.
19. Future physical embodiment interfaces must not have physical side effects until explicitly integrated and authorized.

## Autonomous Learning Lifecycle

```text
Experience
    ↓
Memory
    ↓
Verification
    ↓
Thought / Simulation / Cognitive Roles
    ↓
Dataset Curation
    ↓
Protected Train/Validation/Test Split
    ↓
Idle Resource Check
    ↓
QLoRA Candidate Training
    ↓
Candidate Evaluation
    ├── FAIL → Archive
    └── PASS → Canary / Promote
                    ↓
                 Champion
                    ↓
               Next NOVA version
```

The objective is **measurable autonomous improvement**, not uncontrolled recursive self-training.

## Agile Sprint Lifecycle Protocol

Each sprint must proceed through:

1. **Scrum Master:** Sprint task breakdown and `task.md` initialization.
2. **SDET Architect:** Unit, integration, performance and negative test cases written before implementation.
3. **Dev Architect & Senior SDE:** Implementation on `feature/<sprint-name>` followed by code review.
4. **Security Officer:** Applicable security, sandboxing, prompt-injection and data-boundary audit.
5. **SDET Quality Gate:** Full applicable automated test suite execution.
6. **Product Owner & DevOps:** Acceptance criteria verification, release authorization and GitHub PR.

### Evidence requirement

A sprint is not complete merely because tests pass.

Where applicable, provide:

```text
implementation
+ automated test evidence
+ runtime/hardware evidence
+ configuration/documentation
+ acceptance report
```

## Sprint Dependency Rule

```text
Sprint 00
  ↓
01 → 02
  ↓
03 → 04
  ↓
05 → 06
  ↓
07 → 08
  ↓
09 → 10
  ↓
11
  ↓
12
  ↓
13
  ↓
14 → 15
  ↓
16 → 17
  ↓
18
  ↓
19
```

Parallel work is allowed only when a sprint's required interfaces and acceptance gates already exist.

## Definition of Done

A sprint is **DONE** only when:

- acceptance criteria are satisfied;
- required tests pass;
- negative/error paths are tested;
- artifacts are versioned;
- required runtime/hardware measurements are recorded;
- no known critical regression is left undocumented;
- code review is complete;
- sprint evidence is linked from the project tracking system.

## Project North Star

> **Build NOVA as a measurable, locally running, continuously improving AI system whose memory, experiments, training, evaluation and capabilities evolve through explicit evidence and reversible versioning.**
