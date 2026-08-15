# Project NOVA 2.0: Master Sprints Index

This directory contains the detailed, granular Sprint Plans for executing **Project NOVA 2.0** under the Multi-Agent Agile Development Framework.

---

## Master Sprint Directory & Phase Mapping

| Sprint ID | Target Phase | Sprint Name & Focus | Key Deliverables | Sprint Plan File |
| :--- | :--- | :--- | :--- | :--- |
| **Sprint 00** | Phase 0 | **Environment & Local Inference Benchmark** | Hardware inspection, Ollama pull, Python 3.11/CUDA check, VRAM benchmark script | [`sprint_00_phase_0_inference_benchmark.md`](./sprint_00_phase_0_inference_benchmark.md) |
| **Sprint 01** | Phase 1 | **ModelProvider Abstraction Layer** | Abstract Base Class `ModelProvider`, `OllamaProvider`, async streaming, retry backoff | [`sprint_01_phase_1_model_provider_abstraction.md`](./sprint_01_phase_1_model_provider_abstraction.md) |
| **Sprint 02** | Phase 1 | **Identity Engine & FastAPI Server** | `identity.yaml`, `IdentityManager`, asynchronous FastAPI chat endpoints & WebSockets | [`sprint_02_phase_1_identity_and_fastapi_server.md`](./sprint_02_phase_1_identity_and_fastapi_server.md) |
| **Sprint 03** | Phase 2 | **SQLite Memory Store & Data Models** | SQLAlchemy memory tables, provenance tracking, lifecycle statuses, CRUD transactions | [`sprint_03_phase_2_sqlite_memory_engine.md`](./sprint_03_phase_2_sqlite_memory_engine.md) |
| **Sprint 04** | Phase 2 | **Vector Embeddings & 5-Factor Retrieval** | ChromaDB index, FastEmbed CPU embeddings, 5-weight hybrid retrieval formula | [`sprint_04_phase_2_vector_retrieval_and_consolidation.md`](./sprint_04_phase_2_vector_retrieval_and_consolidation.md) |
| **Sprint 05** | Phase 3 | **Experience Extraction & Confidence Scoring** | Conversational assertion parser, confidence scoring (0.0-1.0), provenance ledger | [`sprint_05_phase_3_experience_extraction_and_confidence.md`](./sprint_05_phase_3_experience_extraction_and_confidence.md) |
| **Sprint 06** | Phase 3 | **Contradiction Engine & Error Journal** | Contradiction detector, `SUPERSEDED` state transitions, Error Journal & pattern clustering | [`sprint_06_phase_3_contradiction_and_error_journal.md`](./sprint_06_phase_3_contradiction_and_error_journal.md) |
| **Sprint 07** | Phase 4 | **Autonomous Thought Engine** | Structured thought cycles (seed $\rightarrow$ hypothesis $\rightarrow$ next question), token budget circuit breakers | [`sprint_07_phase_4_autonomous_thought_engine.md`](./sprint_07_phase_4_autonomous_thought_engine.md) |
| **Sprint 08** | Phase 4 | **Metacognition & Self-Criticism** | Multi-step critic prompt auditing for circular logic, hallucinations, and overconfidence | [`sprint_08_phase_4_self_criticism_and_refinement.md`](./sprint_08_phase_4_self_criticism_and_refinement.md) |
| **Sprint 09** | Phase 5 | **Dream Generator & Simulation Isolation** | Novelty scenario generator, strict `SIMULATION` metadata isolation & database checks | [`sprint_09_phase_5_dream_engine_and_simulation_tagging.md`](./sprint_09_phase_5_dream_engine_and_simulation_tagging.md) |
| **Sprint 10** | Phase 5 | **Dream Reflection & Hypothesis Queue** | Reflection pipeline extracting insights and routing them as `HYPOTHESIS` candidates | [`sprint_10_phase_5_dream_reflection_and_consolidation.md`](./sprint_10_phase_5_dream_reflection_and_consolidation.md) |
| **Sprint 11** | Phase 6 | **Sequential Multi-Agent Roles** | Sequential Researcher, Critic, Simulator, and Verifier roles on single 6GB GPU instance | [`sprint_11_phase_6_sequential_multi_agent_system.md`](./sprint_11_phase_6_sequential_multi_agent_system.md) |
| **Sprint 12** | Phase 7 | **Dataset Curator & Quality Gate** | ShareGPT/Alpaca JSONL exporter, duplicate cosine filter, synthetic content ratio cap | [`sprint_12_phase_7_dataset_curator_and_quality_gate.md`](./sprint_12_phase_7_dataset_curator_and_quality_gate.md) |
| **Sprint 13** | Phase 8 | **QLoRA 4-bit Training Pipeline** | Hugging Face + PEFT/Unsloth 4-bit QLoRA trainer, batch=1 grad accum, checkpoint engine | [`sprint_13_phase_8_qlora_training_pipeline.md`](./sprint_13_phase_8_qlora_training_pipeline.md) |
| **Sprint 14** | Phase 9 | **Hardware Telemetry & Idle Detector** | User inactivity monitor, AC power & battery check, NVML GPU temp governor (< 78°C) | [`sprint_14_phase_9_idle_detection_and_resource_governor.md`](./sprint_14_phase_9_idle_detection_and_resource_governor.md) |
| **Sprint 15** | Phase 9 | **Closed-Loop Idle Training Engine** | Background training orchestrator with instant user chat interrupt & memory release | [`sprint_15_phase_9_autonomous_training_loop.md`](./sprint_15_phase_9_autonomous_training_loop.md) |
| **Sprint 16** | Phase 10 | **Benchmark Evaluation Suite** | 100+ multi-dimensional benchmark test cases across factuality, logic, memory, and safety | [`sprint_16_phase_10_evaluation_benchmark_suite.md`](./sprint_16_phase_10_evaluation_benchmark_suite.md) |
| **Sprint 17** | Phase 10 | **Model Promotion & Rollback Engine** | Atomic champion adapter swap on pass, automatic rollback on regression, model ledger | [`sprint_17_phase_10_model_registry_promotion_rollback.md`](./sprint_17_phase_10_model_registry_promotion_rollback.md) |
| **Sprint 18** | Phase 11 | **Controlled Self-Improvement Engine** | Prompt tuning, hyperparameter auto-tuner, sandboxed code candidate validation | [`sprint_18_phase_11_controlled_self_improvement.md`](./sprint_18_phase_11_controlled_self_improvement.md) |
| **Sprint 19** | Phase 12 | **Sandboxed Tools & Embodiment** | Sandboxed filesystem/shell/web tools, permission policy engine, embodiment interfaces | [`sprint_19_phase_12_sandboxed_tools_and_embodiment.md`](./sprint_19_phase_12_sandboxed_tools_and_embodiment.md) |

---

## Agile Sprint Lifecycle Protocol
Each sprint must strictly proceed through the 6-stage Persona Gate Sequence:
1. **Scrum Master:** Sprint task breakdown and `task.md` initialization.
2. **SDET Architect:** Test Cases Catalog (Unit, Integration, Performance) written *before* code.
3. **Dev Architect & Senior SDE:** Implementation on `feature/<sprint-name>` + Dev Code Review.
4. **Security Officer:** OWASP, sandboxing, and prompt injection audit.
5. **SDET Quality Gate:** Full automated test suite execution (100% green required).
6. **Product Owner & DevOps:** Acceptance criteria verification, release authorization & GitHub PR.
