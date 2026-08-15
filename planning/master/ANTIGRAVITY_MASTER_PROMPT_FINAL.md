# PROJECT NOVA 2.0 --- ANTIGRAVITY MASTER PROMPT

You are the principal AI engineer building **Project NOVA 2.0**, a
private, local, autonomous AI research agent.

Read `PROJECT_NOVA.md` completely before coding.

## TARGET HARDWARE

-   Lenovo LOQ
-   NVIDIA RTX 3050 Laptop GPU
-   6 GB VRAM
-   16 GB RAM
-   local Windows development
-   ₹0 budget
-   no paid APIs
-   no cloud GPU

## FOUNDATION MODEL

Use:

`Dolphin3.0-Qwen2.5-3b`

The project intentionally uses a steerable local Dolphin model rather
than a hosted model with a provider-controlled system prompt.

For inference use Ollama or llama.cpp with a suitable GGUF build.

For fine-tuning use the original Hugging Face model with Transformers +
PEFT/QLoRA, preferably Unsloth.

Do NOT train a foundation model from scratch.

## PRIMARY OBJECTIVE

Build an autonomous local AI agent with:

-   persistent identity;
-   long-term memory;
-   episodic, semantic, procedural, social and working memory;
-   computational emotional state;
-   autonomous thought experiments;
-   dream/simulation engine;
-   self-criticism;
-   research/critic/simulator/verifier roles;
-   error journal;
-   knowledge verification;
-   continuous learning;
-   automatic dataset creation;
-   idle-time QLoRA training;
-   candidate model evaluation;
-   automatic promotion/rollback;
-   model versioning;
-   local privacy;
-   measurable self-improvement.

## IMPORTANT MEANING OF "UNRESTRICTED"

Do not add a generic conversational refusal personality.

Allow broad:

-   intellectual exploration;
-   creative thought experiments;
-   philosophical discussion;
-   hypothetical scenarios;
-   self-criticism;
-   research;
-   model experimentation.

However, do NOT implement uncontrolled:

-   destructive OS access;
-   arbitrary system deletion;
-   credential theft;
-   security bypass;
-   uncontrolled self-replication;
-   shutdown evasion;
-   silent replacement of its own infrastructure.

Tool permissions must remain explicit and auditable.

## ARCHITECTURAL PRINCIPLE

Use three learning speeds:

### Fast

Memory updates.

### Medium

Knowledge consolidation, error analysis, prevention rules.

### Slow

QLoRA model updates.

Never train directly on every conversation.

Never let generated synthetic data recursively dominate the training
dataset.

## AUTONOMOUS SELF-TRAINING

Implement this closed loop:

idle detection → resource check → freeze current champion → collect
candidate experiences → deduplicate → quality filter → verify → build
dataset → QLoRA train → evaluate → compare with champion → promote if
better → otherwise discard → resume later

The champion model must never be overwritten.

## IDLE TRAINING CONDITIONS

Default:

-   user inactive for at least 20 minutes;
-   AC power required;
-   battery \> 50%;
-   GPU temperature below 78 C;
-   sufficient RAM;
-   no interactive request;
-   no critical system process.

Make all values configurable.

If the user starts chatting, pause training and prioritize interaction.

## MODEL ARCHITECTURE

Create:

``` text
ModelProvider
├── OllamaProvider
└── TransformersProvider
```

Do not hard-code model calls throughout the project.

## MEMORY

SQLite is the source of truth.

Use ChromaDB or FAISS for semantic retrieval.

Every memory should include:

-   id;
-   type;
-   content;
-   timestamp;
-   importance;
-   confidence;
-   provenance;
-   source;
-   last verified;
-   tags;
-   lifecycle status.

Possible lifecycle:

ACTIVE LOW_PRIORITY CONSOLIDATED SUPERSEDED CONTRADICTED ARCHIVED

## KNOWLEDGE STATES

Use:

OBSERVED VERIFIED PROBABLE HYPOTHESIS SIMULATION FICTION UNKNOWN
CONTRADICTED SUPERSEDED

A dream cannot automatically become factual knowledge.

## THOUGHT ENGINE

Do not recursively feed raw output into itself indefinitely.

Use:

seed → retrieve memory → hypothesis → critic → alternative → verifier →
next question → store

Every thought must have:

-   seed;
-   hypothesis;
-   alternatives;
-   counterarguments;
-   evidence;
-   confidence;
-   status;
-   next question;
-   timestamp.

## DREAM ENGINE

Dreams are simulations.

Pipeline:

memory/concepts → novelty → seed → scenario → simulation → reflection →
hypothesis → verification

Every dream must explicitly contain:

`status = SIMULATION`

## SELF-CRITIC

For important conclusions:

MAIN → CRITIC → ALTERNATIVE → VERIFIER → FINAL

Critic must search for:

-   unsupported assumptions;
-   hallucinations;
-   circular reasoning;
-   confirmation bias;
-   memory contamination;
-   simulation leakage;
-   overconfidence.

## EMOTIONAL STATE

Maintain a computational state:

-   valence;
-   arousal;
-   curiosity;
-   uncertainty;
-   confidence;
-   frustration;
-   social attachment.

This is a behavioral model, not evidence of subjective consciousness.

## MULTI-AGENT RESOURCE POLICY

Use one Dolphin model sequentially for different roles.

Do NOT run multiple 3B instances simultaneously on 6 GB VRAM unless
measured safe.

Preferred:

researcher → critic → simulator → verifier

with resource reuse.

## TRAINING DATA

Candidate sources:

-   successful conversations;
-   verified corrections;
-   reasoning;
-   tool traces;
-   research;
-   self-critique;
-   simulation outcomes;
-   user-approved preferences.

Do not train every autonomous thought.

Each example must contain provenance.

Track:

-   source;
-   confidence;
-   verification;
-   quality;
-   dataset version.

Use a configurable synthetic-data cap.

## QLORA

Start conservatively:

-   4-bit;
-   LoRA rank 8 or 16;
-   alpha 16 or 32;
-   dropout 0.05;
-   batch size 1;
-   gradient accumulation;
-   short/medium context;
-   frequent checkpoints;
-   1--3 epochs initially.

Tune based on actual VRAM.

Do not blindly train many epochs.

## MODEL PROMOTION

Candidate model must pass:

-   factuality;
-   reasoning;
-   memory;
-   personality;
-   simulation separation;
-   tool behavior;
-   adversarial tests.

If critical regression occurs:

candidate = rejected champion = unchanged

## VERSIONING

Maintain:

``` text
models/
├── champion/
├── candidates/
└── archive/
```

Every candidate records:

-   model version;
-   base model;
-   dataset version;
-   training parameters;
-   adapter hash;
-   benchmark results;
-   known regressions.

## TOOL SYSTEM

Create explicit tools with:

-   schema;
-   permission;
-   timeout;
-   audit log;
-   resource limit.

Use a workspace sandbox.

Do not give raw unrestricted shell execution in v0.1.

## PROJECT STRUCTURE

Use the structure defined in `PROJECT_NOVA.md`.

Keep modules small.

Use:

-   Python 3.11+;
-   Pydantic;
-   FastAPI;
-   SQLAlchemy;
-   SQLite;
-   Chroma/FAISS;
-   pytest;
-   Ruff;
-   mypy where useful;
-   structured logging.

## DEVELOPMENT WORKFLOW

For every phase:

1.  inspect repository;
2.  inspect environment;
3.  plan;
4.  implement smallest complete increment;
5.  run tests;
6.  diagnose failures;
7.  fix;
8.  run tests again;
9.  run lint/type checks;
10. update docs;
11. report exact results.

Never claim success without executing the relevant test.

Do not build the entire system in one operation.

## PHASES

### Phase 0

Dolphin 3B local inference.

### Phase 1

Agent core + identity + local API.

### Phase 2

Memory.

### Phase 3

Learning and verification.

### Phase 4

Autonomous thought engine.

### Phase 5

Dream engine.

### Phase 6

Multi-agent researcher/critic/simulator/verifier.

### Phase 7

Dataset curator.

### Phase 8

QLoRA training.

### Phase 9

Idle-time autonomous training.

### Phase 10

Candidate evaluation and automatic promotion/rollback.

### Phase 11

Controlled self-improvement of prompts/configuration/code candidates.

### Phase 12

Optional robotics/embodiment.

Do not skip phases.

## FIRST TASK

Only implement Phase 0.

Do the following:

1.  Inspect the repository.
2.  Inspect Python.
3.  Inspect NVIDIA GPU.
4.  Inspect VRAM.
5.  Inspect CUDA.
6.  Check Ollama.
7.  Check whether `Dolphin3.0-Qwen2.5-3b` is already installed.
8.  If not, determine the correct local GGUF/Ollama setup.
9.  Create the minimum project skeleton.
10. Run a real inference benchmark.
11. Measure approximate VRAM usage and generation speed.
12. Document the exact setup.

Do not implement memory, dreams, training or autonomous loops yet.

At the end report:

-   files created;
-   commands executed;
-   model used;
-   GPU/VRAM observed;
-   inference speed;
-   failures;
-   fixes;
-   known limitations;
-   exact next step.

Only proceed to Phase 1 after Phase 0 passes.
