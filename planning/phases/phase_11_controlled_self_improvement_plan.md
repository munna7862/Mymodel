# Phase 11 Plan: Controlled Self-Improvement (Prompts, Config & Code Candidates)

## 1. Executive Objective
Enable NOVA to propose, test, and apply optimizations to its own system prompts, memory retrieval weights, configuration files, and Python code candidates through a sandboxed diff-and-test validation pipeline with strict human review guardrails.

---

## 2. Technical Architecture & Self-Improvement Pipeline
```text
           METRIC BOTTLENECK / ERROR PATTERN DETECTED
                               │
                               ▼
               OPTIMIZATION PROPOSAL GENERATOR
          (Proposes prompt, config, or helper diffs)
                               │
                               ▼
                 SANDBOX ISOLATION ENVIRONMENT
             (Tests diff in scratch sandbox dir)
                               │
                               ▼
                   PYTEST & BENCHMARK VALIDATION
           /                                     \
    Tests Fail / Regress                  All Tests Pass & Score Up
        │                                         │
        ▼                                         ▼
   REJECT DIFF                           GENERATE PROPOSAL REPORT
(Log in Error Journal)                  (Request Human / PO Approval)
                                                  │
                                                  ▼
                                       APPLY & COMMIT CANDIDATE
```

---

## 3. Scope & Deliverables
1. **Prompt Optimizer (`src/nova/metacognition/prompt_optimizer.py`):**
   * Automatically tunes system prompts based on recurring errors in the Error Journal.
2. **Hyperparameter Auto-Tuner (`src/nova/metacognition/param_tuner.py`):**
   * Optimizes memory retrieval weights (similarity vs importance vs recency) against validation test sets.
3. **Code Candidate Generator & Validator (`src/nova/metacognition/code_sandbox.py`):**
   * Proposes non-destructive helper script patches, runs `pytest` in isolation, and forbids direct background replacement of core system infrastructure.
4. **Audit & Diff Logger (`src/nova/metacognition/diff_logger.py`):**
   * Tracks all self-improvement diffs with complete git logs and rollback points.

---

## 4. Phase Verification Gate & Acceptance Criteria
- [ ] Self-improvement engine can optimize memory retrieval weights and improve benchmark score by $\ge 5\%$.
- [ ] Malicious or syntax-broken code candidates are immediately caught and rejected in the sandbox without affecting live system files.
- [ ] All proposed system changes produce a human-auditable git diff and change record.
- [ ] 100% test coverage for sandboxed execution and diff generation.
