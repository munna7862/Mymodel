# Project NOVA 2.0: Master Phases Roadmap

Project NOVA 2.0 is a local autonomous AI research-agent project optimized for a Lenovo LOQ with NVIDIA RTX 3050 6 GB VRAM and 16 GB RAM.

Primary model:

`Dolphin3.0-Qwen2.5-3b`

Inference is local through Ollama. Fine-tuning is performed separately using the Hugging Face model with QLoRA.

No paid cloud API or cloud GPU is required.

---

# Architecture

```text
Phase 0  Local Model + Hardware Baseline
   ↓
Phase 1  Agent Core + Identity + API
   ↓
Phase 2  Persistent Hybrid Memory
   ↓
Phase 3  Learning + Verification + Errors
   ↓
Phase 4  Autonomous Thought
   ↓
Phase 5  Dreams / Simulation
   ↓
Phase 6  Sequential Cognitive Roles
   ↓
Phase 7  Training Dataset Curation
   ↓
Phase 8  QLoRA Candidate Training
   ↓
Phase 9  Idle Autonomous Training
   ↓
Phase 10 Evaluation + Promotion + Rollback
   ↓
Phase 11 Controlled Self-Improvement
   ↓
Phase 12 Sandboxed Tools + Embodiment Interfaces
   ↓
Phase 13 Production Orchestrator & Live Dashboard
   ↓
Phase 14 Internet & Web Ingestion Training Pipeline
   ↓
Phase 15 Autonomous Web Search, Recursive Crawling & Deep Research Synthesis
   ↓
Phase 16 Entity-Relation Knowledge Graph & Automated Belief Revision
   ↓
Phase 17 Zero-Downtime Ollama Hot-Reloading, DPO Alignment & Automated Canary Rollback
   ↓
Phase 18 Autonomous ReAct Multi-Step Tool Planner & Execution DAG
   ↓
Phase 19 Universal Real-Time Web GUI Dashboard & Mission Telemetry Visualizer
```

# Phase Index

| Phase | Name | Sprint | Primary Result |
|---|---|---:|---|
| 0 | Model & Local Inference | 0 | Measured Dolphin 3B local baseline |
| 1 | Agent Core & Identity API | 1-2 | Working local NOVA runtime |
| 2 | Hybrid Memory | 3-4 | Persistent, rebuildable memory |
| 3 | Learning & Verification | 5-6 | Evidence-aware learning loop |
| 4 | Autonomous Thought | 7-8 | Bounded self-directed thinking |
| 5 | Dreams & Simulation | 9-10 | Isolated simulation engine |
| 6 | Cognitive Roles | 11 | Sequential researcher/critic/simulator/verifier |
| 7 | Dataset Curation | 12 | Versioned training datasets |
| 8 | QLoRA | 13 | Candidate adapters |
| 9 | Idle Training | 14-15 | Background autonomous training |
| 10 | Evaluation | 16-17 | Champion/candidate lifecycle |
| 11 | Self-Improvement | 18 | Controlled system optimization |
| 12 | Tools & Embodiment | 19 | Audited capabilities + future interfaces |
| 13 | Production Orchestrator | 20 | Unified runtime, research missions, dashboard & CLI |
| 14 | Web Ingestion & Training | 21-22 | Autonomous web crawling, Q&A synthesis & 4-bit QLoRA web training |
| 15 | Autonomous Web Search | 23 | Multi-engine search, recursive citation crawling & dossiers |
| 16 | Knowledge Graph & Beliefs | 24 | Relational knowledge graph & Truth Maintenance System |
| 17 | Ollama Hot-Reload & DPO | 25 | Zero-downtime model deployment, DPO & canary rollback |
| 18 | Autonomous ReAct Planner | 26 | Multi-step tool planner, execution DAG & workspace rollback |
| 19 | Web GUI Dashboard | 27 | SPA dashboard, live cognitive stream & hardware gauges |

# Non-Negotiable Engineering Rules

1. Phase N+1 cannot start until Phase N passes its acceptance gate.
2. Every phase must have executable tests.
3. Hardware limits are measured, not guessed.
4. SQLite is authoritative for persistent memory.
5. Vector indexes are rebuildable.
6. Provenance is mandatory for memories, thoughts, dreams and training samples.
7. Simulation is never factual by default.
8. Unverified model output is never automatically promoted to verified knowledge.
9. Synthetic training data has a configurable hard cap.
10. Protected evaluation data never enters autonomous training.
11. The champion model is immutable during candidate training.
12. Candidate models require evaluation before promotion.
13. Security-critical code/configuration cannot be autonomously modified.
14. User interaction always has higher priority than background work.
15. All autonomous loops have time, token and iteration budgets.
16. Every autonomous change is auditable and reversible.

# Sprint Execution Contract

Each sprint follows:

```text
Inspect
  ↓
Plan
  ↓
Implement
  ↓
Unit tests
  ↓
Integration tests
  ↓
Hardware/runtime validation where applicable
  ↓
Document
  ↓
Acceptance gate
  ↓
Sign-off
```

No "implemented" status is valid without evidence from tests or runtime execution.

# Model Strategy

## Inference

```text
Ollama
  ↓
Dolphin3.0-Qwen2.5-3b GGUF
```

## Training

```text
Hugging Face Dolphin3.0-Qwen2.5-3b
  ↓
4-bit NF4
  ↓
QLoRA
  ↓
candidate adapter
  ↓
evaluation
  ↓
promotion or rejection
```

Do not train from GGUF.

# Autonomous Learning Loop

```text
Experience
 ↓
Memory
 ↓
Verification
 ↓
Thought / Dream / Research
 ↓
Curated training candidate
 ↓
Protected quality gate
 ↓
Idle detection
 ↓
QLoRA
 ↓
Candidate
 ↓
Evaluation
 ├── fail → archive
 └── pass → champion
```

# Important Reality Check

NOVA is designed to become increasingly autonomous, but autonomy is implemented as a controlled engineering loop rather than an uncontrolled recursive process.

The system does not assume that model-generated thoughts are automatically true, useful or safe to train on.

The objective is:

> measurable autonomous improvement, with evidence, versioning and rollback.

# Files

Each phase has its own implementation plan:

- `phase_0_model_inference_plan.md`
- `phase_1_agent_core_identity_api_plan.md`
- `phase_2_hybrid_memory_system_plan.md`
- `phase_3_learning_verification_error_journal_plan.md`
- `phase_4_autonomous_thought_loop_plan.md`
- `phase_5_dream_simulation_engine_plan.md`
- `phase_6_multi_agent_cognitive_system_plan.md`
- `phase_7_training_dataset_curation_plan.md`
- `phase_8_qlora_training_pipeline_plan.md`
- `phase_9_idle_autonomous_training_plan.md`
- `phase_10_model_evaluation_promotion_rollback_plan.md`
- `phase_11_controlled_self_improvement_plan.md`
- `phase_12_sandboxed_tools_and_embodiment_plan.md`
