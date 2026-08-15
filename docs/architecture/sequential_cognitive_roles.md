# Architecture: Sequential Cognitive Roles (Phase 6 / Sprint 11)

## 1. System Philosophy & Objectives
The sequential cognitive roles architecture decomposes complex analytical reasoning into four specialized, dialectical stages conditioned on a **single local model provider**:

1. **Researcher**: Investigative inquiry decomposition, evidence extraction, citation mapping.
2. **Critic**: Adversarial scrutiny, assumption challenge, counterexample synthesis, vulnerability scoring.
3. **Simulator**: Counterfactual branch projection, step-by-step state perturbation, failure mode analysis.
4. **Verifier**: Holistic multi-perspective synthesis, contradiction resolution, anti-consensus firewall enforcement, and authoritative state determination.

---

## 2. Resource Envelope & Concurrency Governance
Local small-scale hardware (such as 8GB VRAM RTX GPUs) cannot safely run four concurrent model instances in parallel without VRAM thrashing or OOM degradation.
Sprint 11 enforces:
- **Strict Single-Model Lock (`asyncio.Lock`)**: Inferences execute 100% sequentially.
- **Dynamic Context Compaction**: Intermediate role scratchpads are compacted into high-density summaries, keeping context growth $O(1)$ per stage.
- **Hardware Telemetry Integration**: Hardware VRAM usage and execution latency are tracked per stage.

---

## 3. Epistemic Anti-Consensus Firewall
A critical vulnerability in LLM multi-agent systems is "hallucinated consensus"—agents reinforcing each other's unsupported assertions without empirical grounding.
Sprint 11 implements a hard firewall in `VerifierRole`:
```text
If state == VERIFIED and evidence_refs == 0:
    Downgrade state -> HYPOTHESIS
```
This guarantees that unsupported consensus cannot contaminate factual memory.
