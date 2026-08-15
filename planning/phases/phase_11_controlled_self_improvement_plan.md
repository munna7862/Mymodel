# Phase 11 Plan: Controlled Self-Improvement

## 1. Executive Objective

Allow NOVA to propose improvements to prompts, retrieval parameters, configuration and selected helper code without allowing the live system to silently rewrite itself.

## 2. Improvement Classes

### Tier 1: Automatic candidates

- retrieval weights;
- thresholds;
- prompt variants;
- non-critical configuration.

### Tier 2: Human-approved candidates

- agent prompts;
- orchestration logic;
- helper code.

### Tier 3: Never autonomous

- security policy;
- credential handling;
- model promotion policy;
- protected benchmark;
- shutdown/interrupt mechanisms.

## 3. Pipeline

```text
Bottleneck
  ↓
Proposal
  ↓
Immutable baseline
  ↓
Isolated candidate workspace
  ↓
Tests
  ↓
Protected benchmark
  ↓
Diff + metrics
  ↓
Approval policy
  ↓
Apply
  ↓
Record
```

## 4. Evaluation Integrity

A self-improvement candidate must not generate its own success metric solely from data it created.

Use:

- fixed tests;
- protected evaluation;
- deterministic fixtures;
- independent comparison.

## 5. Code Candidates

Code execution must happen in a real isolation boundary where possible.

A temporary directory alone is not a security sandbox.

The live process must not import candidate code directly.

## 6. Sprint 18A

- proposal model;
- diff schema;
- retrieval/prompt candidates;
- benchmark comparison.

## 7. Sprint 18B

- code candidate isolation;
- test execution;
- approval workflow;
- audit log.

## 8. Acceptance Gate

- [ ] Candidate changes never modify live files before approval.
- [ ] Protected evaluation is used.
- [ ] Failed candidates are discarded.
- [ ] Every change has a diff and metadata.
- [ ] Security-critical configuration cannot be self-modified.
- [ ] Retrieval optimization can be demonstrated on a fixed fixture.
- [ ] 100% Phase 11 tests pass.
