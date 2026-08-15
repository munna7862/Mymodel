# Project NOVA 2.0: Master Phases Roadmap

This directory contains the authoritative architecture and milestone breakdown for all 13 development phases of **Project NOVA 2.0**, optimized for the **Lenovo LOQ (NVIDIA RTX 3050 6GB VRAM, 16GB RAM)** with zero paid cloud dependencies.

---

## Phase Index & Architecture Breakdown

| Phase ID | Phase Name | Focus & Core Milestones | Sprint Range | Plan File |
| :--- | :--- | :--- | :--- | :--- |
| **Phase 0** | **Model & Local Inference** | CUDA/GPU verification, Ollama daemon, Dolphin 3B Q4_K_M GGUF pull, VRAM & inference benchmarking | Sprint 0 | [`phase_0_model_inference_plan.md`](./phase_0_model_inference_plan.md) |
| **Phase 1** | **Agent Core & Identity API** | `ModelProvider` abstraction (Ollama/Transformers), Identity YAML manager, FastAPI async chat server | Sprint 1 – 2 | [`phase_1_agent_core_identity_api_plan.md`](./phase_1_agent_core_identity_api_plan.md) |
| **Phase 2** | **Hybrid Memory Engine** | SQLite source-of-truth, ChromaDB/FAISS vector embeddings, 5-weight hybrid retrieval, memory consolidation | Sprint 3 – 4 | [`phase_2_hybrid_memory_system_plan.md`](./phase_2_hybrid_memory_system_plan.md) |
| **Phase 3** | **Learning & Error Journal** | Experience extraction, confidence scoring, contradiction detection, Error Journal with root-cause analysis | Sprint 5 – 6 | [`phase_3_learning_verification_error_journal_plan.md`](./phase_3_learning_verification_error_journal_plan.md) |
| **Phase 4** | **Autonomous Thought Engine** | Structured thought cycles (seed $\rightarrow$ hypothesis $\rightarrow$ critic $\rightarrow$ alternative $\rightarrow$ verifier), infinite loop circuit breaker | Sprint 7 – 8 | [`phase_4_autonomous_thought_loop_plan.md`](./phase_4_autonomous_thought_loop_plan.md) |
| **Phase 5** | **Dream & Simulation Engine** | Idle dream simulation generator, strict `SIMULATION` metadata isolation, dream reflection & hypothesis conversion | Sprint 9 – 10 | [`phase_5_dream_simulation_engine_plan.md`](./phase_5_dream_simulation_engine_plan.md) |
| **Phase 6** | **Multi-Agent Cognitive Roles** | Sequential single-model role switching (Researcher, Critic, Simulator, Verifier) with strict 6GB VRAM bounds | Sprint 11 | [`phase_6_multi_agent_cognitive_system_plan.md`](./phase_6_multi_agent_cognitive_system_plan.md) |
| **Phase 7** | **Dataset Curation & Gate** | Candidate data extraction, duplicate filtering, provenance tracking, synthetic data ratio cap | Sprint 12 | [`phase_7_training_dataset_curation_plan.md`](./phase_7_training_dataset_curation_plan.md) |
| **Phase 8** | **QLoRA Fine-Tuning Pipeline** | Unsloth / PEFT 4-bit QLoRA trainer, batch=1 gradient accumulation, checkpointing & adapter management | Sprint 13 | [`phase_8_qlora_training_pipeline_plan.md`](./phase_8_qlora_training_pipeline_plan.md) |
| **Phase 9** | **Autonomous Idle Training** | Idle detector (inactivity, AC power, battery, GPU temp < 78°C), background training & user interrupt handler | Sprint 14 – 15 | [`phase_9_idle_autonomous_training_plan.md`](./phase_9_idle_autonomous_training_plan.md) |
| **Phase 10** | **Evaluation & Rollback** | Automated benchmark suite, candidate vs champion regression testing, atomic promotion & instant rollback | Sprint 16 – 17 | [`phase_10_model_evaluation_promotion_rollback_plan.md`](./phase_10_model_evaluation_promotion_rollback_plan.md) |
| **Phase 11** | **Controlled Self-Improvement**| Candidate prompt/config/code optimization, diff generation, sandboxed test execution & validation | Sprint 18 | [`phase_11_controlled_self_improvement_plan.md`](./phase_11_controlled_self_improvement_plan.md) |
| **Phase 12** | **Sandboxed Tools & Embodiment**| Sandboxed OS tools (filesystem, shell, web), permission audit logger, robotics abstraction layer | Sprint 19 | [`phase_12_sandboxed_tools_and_embodiment_plan.md`](./phase_12_sandboxed_tools_and_embodiment_plan.md) |

---

## Strict Execution Principles
1. **No Direct Jumps:** Phase $N+1$ cannot begin until Phase $N$ has all sprint plans executed with 100% green tests and PO sign-off.
2. **Hardware Guardrails:** Every subsystem must respect the 6GB VRAM limit on the RTX 3050.
3. **Data Provenance:** Memory, thoughts, dreams, and training samples must maintain immutable source and status tags.
