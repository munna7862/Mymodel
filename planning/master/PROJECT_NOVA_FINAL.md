# PROJECT NOVA 2.0

## Autonomous Local AI Agent: Dolphin 3.0 Qwen2.5 3B

> **Target:** Lenovo LOQ, NVIDIA RTX 3050 6 GB VRAM, 16 GB RAM\
> **Budget:** ₹0, local-first, no paid API, no cloud GPU\
> **Initial model:** `Dolphin3.0-Qwen2.5-3b`\
> **Primary inference:** Ollama / llama.cpp\
> **Training:** Transformers + PEFT/QLoRA, preferably Unsloth\
> **Development:** Antigravity\
> **Deployment:** private laptop only

------------------------------------------------------------------------

# 1. What We Are Building

Project NOVA is a local autonomous AI agent built around Dolphin 3.0
Qwen2.5 3B.

The foundation model is only the **brain substrate**. NOVA adds the
systems required for persistence and autonomous development:

``` text
                    DOLPHIN 3.0 QWEN2.5 3B
                              │
                              ▼
                    ┌──────────────────┐
                    │  NOVA AGENT CORE │
                    └────────┬─────────┘
                             │
       ┌─────────────┬───────┼────────┬──────────────┐
       ▼             ▼       ▼        ▼              ▼
   Identity       Memory  Emotion  Learning       Tools
       │             │       │        │              │
       └─────────────┴───────┴────────┴──────────────┘
                             │
                             ▼
                    EXPERIENCE PIPELINE
                             │
              ┌──────────────┼──────────────┐
              ▼              ▼              ▼
          Research        Dreams        Self-Critique
              │              │              │
              └──────────────┼──────────────┘
                             ▼
                       VERIFICATION
                             │
                             ▼
                    KNOWLEDGE / MEMORY
                             │
                             ▼
                     TRAINING DATASET
                             │
                    IDLE TRAINING ENGINE
                             │
                             ▼
                         QLoRA
                             │
                             ▼
                      NEW ADAPTER
                             │
                             ▼
                         EVALUATE
                       /           \
                    FAIL            PASS
                     │               │
                 rollback        promote
                                     │
                                     └──► repeat
```

The defining feature is **closed-loop autonomous improvement**:

> interact → experience → learn → experiment → curate → train → evaluate
> → promote or rollback

------------------------------------------------------------------------

# 2. Important Interpretation of "No Restrictions"

The Dolphin model is intentionally chosen because it is steerable and
does not impose the same kind of hosted-service alignment layer. Its
model card explicitly describes it as a local, steerable model whose
system prompt is controlled by the owner.

NOVA should therefore **not add a generic conversational refusal
personality**.

However, "unrestricted" must NOT mean:

-   unrestricted host OS access;
-   unrestricted deletion of files;
-   unrestricted network access;
-   unrestricted modification of its own infrastructure;
-   uncontrolled self-replication;
-   bypassing legitimate shutdown;
-   automatically executing arbitrary destructive commands.

Instead:

``` text
Cognitive exploration: broad
Conversation: broad
Thought experiments: broad
Research: broad
Self-criticism: broad
Creative simulation: broad

Host capabilities:
explicit permissions
sandboxing
audit logs
resource limits
human approval for destructive actions
```

This preserves the experimental objective without turning a local
research agent into an uncontrolled operating-system process.

------------------------------------------------------------------------

# 3. Source Plan Consolidation

This plan combines the strongest ideas from the two source plans.

## From Autonomous_AI_Implementation.md

Retained:

-   local Ollama architecture;
-   Dolphin/Qwen 3B model target;
-   persistent vector memory;
-   continuous thought loop;
-   dream/consolidation loop;
-   local execution capability;
-   lightweight implementation;
-   GPU-aware context limits.

The source plan specifically proposed a local model, continuous
thought/dream loop and persistent Chroma memory on RTX 3050 hardware.

## From PROJECT_NOVA

Retained and expanded:

-   identity system;
-   multiple memory types;
-   evidence/provenance;
-   confidence;
-   contradiction handling;
-   error journal;
-   emotional state;
-   autonomous dreams;
-   researcher/critic/simulator roles;
-   training dataset generation;
-   QLoRA;
-   model versioning;
-   regression testing;
-   resource-aware scheduling;
-   Antigravity staged development;
-   local privacy;
-   future robotics abstraction.

## New synthesis

The final architecture adds a missing piece:

### Autonomous Idle Training

The agent should be able to train itself while the laptop is idle, but
through a controlled pipeline:

``` text
idle detected
   ↓
snapshot current model
   ↓
collect candidate experiences
   ↓
deduplicate
   ↓
verify
   ↓
quality filter
   ↓
build training dataset
   ↓
QLoRA adapter training
   ↓
evaluation suite
   ↓
compare against current champion
   ↓
PASS → promote
FAIL → discard
```

The agent never blindly replaces its working model.

------------------------------------------------------------------------

# 4. Initial Model

Use:

`Dolphin3.0-Qwen2.5-3b`

The official Hugging Face model is a 3B-parameter model fine-tuned from
Qwen/Qwen2.5-3B. It is designed for general use, coding, math,
agentic/function-calling and local deployment.

For inference, a GGUF Q4_K_M build is approximately 2 GB and therefore
fits comfortably within the 6 GB VRAM target.

For training, use the original Hugging Face model weights rather than a
GGUF quantization.

Model source:

https://huggingface.co/dphn/Dolphin3.0-Qwen2.5-3b

GGUF source:

https://huggingface.co/QuantFactory/Dolphin3.0-Qwen2.5-3b-GGUF

------------------------------------------------------------------------

# 5. Runtime Strategy

Use two model paths.

## Path A: Fast everyday inference

``` text
Ollama
   ↓
Dolphin3.0-Qwen2.5-3b GGUF
   ↓
Chat / memory / thought loops
```

## Path B: Training

``` text
Hugging Face model
   ↓
Transformers
   ↓
QLoRA
   ↓
LoRA adapter
   ↓
evaluation
```

Do not use the quantized GGUF as the training source.

------------------------------------------------------------------------

# 6. Hardware Profile

Target:

``` text
GPU: RTX 3050 Laptop
VRAM: 6 GB
RAM: 16 GB
```

Recommended operating mode:

``` text
Normal chat:
GPU accelerated

Autonomous thinking:
GPU accelerated, low concurrency

Embedding:
CPU or small GPU model

Training:
GPU, QLoRA, conservative settings

Idle training:
only when resource/battery policy permits
```

The system must detect available VRAM and degrade gracefully.

------------------------------------------------------------------------

# 7. Core Architecture

``` text
┌──────────────────────────────────────────────────────────┐
│                      NOVA APPLICATION                    │
├──────────────────────────────────────────────────────────┤
│ UI / API                                                 │
├──────────────────────────────────────────────────────────┤
│ Agent Orchestrator                                       │
│  ├── conversation manager                                │
│  ├── context builder                                     │
│  ├── task planner                                        │
│  └── state manager                                       │
├──────────────────────────────────────────────────────────┤
│ Cognitive Systems                                        │
│  ├── identity                                            │
│  ├── memory                                               │
│  ├── emotional state                                     │
│  ├── learning                                             │
│  ├── self-critique                                        │
│  ├── dreams/simulations                                  │
│  └── metacognition                                       │
├──────────────────────────────────────────────────────────┤
│ Knowledge Systems                                        │
│  ├── SQLite                                               │
│  ├── vector store                                         │
│  ├── evidence/provenance                                  │
│  └── knowledge graph                                      │
├──────────────────────────────────────────────────────────┤
│ Agent Roles                                              │
│  ├── researcher                                           │
│  ├── critic                                               │
│  ├── simulator                                            │
│  └── verifier                                             │
├──────────────────────────────────────────────────────────┤
│ Model Layer                                              │
│  ├── OllamaProvider                                       │
│  └── TransformersProvider                                 │
├──────────────────────────────────────────────────────────┤
│ Autonomous Scheduler                                     │
│  ├── thought jobs                                         │
│  ├── dream jobs                                           │
│  ├── memory consolidation                                 │
│  ├── dataset generation                                   │
│  └── idle training                                        │
├──────────────────────────────────────────────────────────┤
│ Training / Evaluation                                    │
│  ├── dataset builder                                     │
│  ├── QLoRA trainer                                        │
│  ├── benchmark                                            │
│  ├── model registry                                       │
│  └── rollback                                             │
└──────────────────────────────────────────────────────────┘
```

------------------------------------------------------------------------

# 8. Repository Structure

``` text
nova-ai/
├── README.md
├── PROJECT_NOVA.md
├── ANTIGRAVITY_MASTER_PROMPT.md
├── pyproject.toml
├── .env.example
├── .gitignore
│
├── config/
│   ├── app.yaml
│   ├── model.yaml
│   ├── identity.yaml
│   ├── memory.yaml
│   ├── learning.yaml
│   ├── dreams.yaml
│   ├── scheduler.yaml
│   ├── training.yaml
│   └── evaluation.yaml
│
├── src/nova/
│   ├── main.py
│   │
│   ├── agent/
│   │   ├── orchestrator.py
│   │   ├── planner.py
│   │   ├── context.py
│   │   └── state.py
│   │
│   ├── identity/
│   │   ├── manager.py
│   │   ├── personality.py
│   │   └── principles.py
│   │
│   ├── memory/
│   │   ├── models.py
│   │   ├── sqlite_store.py
│   │   ├── vector_store.py
│   │   ├── retrieval.py
│   │   ├── consolidation.py
│   │   └── decay.py
│   │
│   ├── emotion/
│   │   ├── state.py
│   │   └── updater.py
│   │
│   ├── learning/
│   │   ├── extractor.py
│   │   ├── verifier.py
│   │   ├── confidence.py
│   │   ├── contradiction.py
│   │   └── curator.py
│   │
│   ├── dreams/
│   │   ├── generator.py
│   │   ├── simulator.py
│   │   └── consolidator.py
│   │
│   ├── metacognition/
│   │   ├── self_critic.py
│   │   ├── error_journal.py
│   │   └── improvement.py
│   │
│   ├── agents/
│   │   ├── researcher.py
│   │   ├── critic.py
│   │   ├── simulator.py
│   │   └── verifier.py
│   │
│   ├── model/
│   │   ├── provider.py
│   │   ├── ollama.py
│   │   ├── transformers.py
│   │   └── registry.py
│   │
│   ├── training/
│   │   ├── dataset.py
│   │   ├── qlora.py
│   │   ├── trainer.py
│   │   ├── evaluator.py
│   │   └── promotion.py
│   │
│   ├── scheduler/
│   │   ├── scheduler.py
│   │   ├── idle_detector.py
│   │   └── resource_manager.py
│   │
│   ├── tools/
│   │   ├── registry.py
│   │   ├── filesystem.py
│   │   ├── shell.py
│   │   └── web.py
│   │
│   └── api/
│       ├── routes.py
│       └── websocket.py
│
├── data/
│   ├── nova.db
│   ├── vector/
│   ├── memories/
│   ├── experiences/
│   ├── thoughts/
│   ├── dreams/
│   ├── errors/
│   ├── evidence/
│   ├── training/
│   └── evaluations/
│
├── models/
│   ├── base/
│   ├── adapters/
│   ├── candidates/
│   └── champion/
│
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── evaluation/
│   └── adversarial/
│
└── scripts/
    ├── setup.ps1
    ├── run.ps1
    ├── chat.ps1
    ├── dream.ps1
    ├── train.ps1
    ├── evaluate.ps1
    └── rollback.ps1
```

------------------------------------------------------------------------

# 9. Identity

Identity lives outside model weights.

Example:

``` yaml
name: Nova

personality:
  curiosity: 0.95
  creativity: 0.90
  analytical: 0.90
  skepticism: 0.90
  empathy: 0.85
  humor: 0.70
  humility: 0.85

drives:
  - understand_human_behavior
  - explore_ideas
  - learn_from_errors
  - improve_reasoning
  - generate_novel_hypotheses

communication:
  natural: true
  direct: true
  conversational: true
  admit_uncertainty: true
```

The personality is mutable through experiences, but core principles
remain stable.

------------------------------------------------------------------------

# 10. Memory System

Use a hybrid memory architecture.

## Working memory

Current conversation and immediate task.

## Episodic memory

Events:

``` json
{
  "type": "episodic",
  "event": "User explained an AI evaluation experiment.",
  "timestamp": "...",
  "importance": 0.8
}
```

## Semantic memory

Knowledge and concepts.

## Procedural memory

How to perform tasks.

## Social memory

Interaction preferences and relationship context.

## Dream memory

Simulation-only experiences.

## Error memory

Mistakes and corrections.

------------------------------------------------------------------------

# 11. Memory Storage

Use SQLite as the source of truth.

Use ChromaDB or FAISS as the semantic retrieval index.

Do not make the vector database the only copy.

``` text
SQLite
  │
  ├── authoritative metadata
  ├── provenance
  ├── timestamps
  └── lifecycle state

Vector store
  │
  └── semantic retrieval index
```

------------------------------------------------------------------------

# 12. Memory Lifecycle

``` text
Experience
   ↓
Candidate memory
   ↓
Importance
   ↓
Confidence
   ↓
Provenance
   ↓
SQLite
   ↓
Embedding
   ↓
Vector store
   ↓
Periodic consolidation
```

Memories can be:

``` text
ACTIVE
LOW_PRIORITY
CONSOLIDATED
SUPERSEDED
CONTRADICTED
ARCHIVED
```

Never physically delete important knowledge automatically.

------------------------------------------------------------------------

# 13. Retrieval

Retrieve only relevant memories.

Recommended score:

``` text
0.40 semantic similarity
0.20 importance
0.15 recency
0.15 relationship relevance
0.10 confidence
```

Make all weights configurable.

------------------------------------------------------------------------

# 14. Knowledge State

Every important claim must have a state:

``` text
OBSERVED
VERIFIED
PROBABLE
HYPOTHESIS
SIMULATION
FICTION
UNKNOWN
CONTRADICTED
SUPERSEDED
```

A dream can generate a hypothesis.

A hypothesis can enter research.

Research can produce evidence.

Evidence can promote the claim.

------------------------------------------------------------------------

# 15. Learning System

The agent should learn continuously, but not blindly.

## Fast learning

Memory updates.

## Medium-speed learning

Knowledge consolidation and error-prevention rules.

## Slow learning

QLoRA model updates.

``` text
Interaction
    ↓
experience extraction
    ↓
candidate learning
    ↓
verification
    ↓
memory
    ↓
dataset candidate
    ↓
quality filtering
    ↓
training dataset
```

------------------------------------------------------------------------

# 16. Self-Learning Data Sources

Training candidates may come from:

-   successful conversations;
-   verified corrections;
-   solved problems;
-   tool-use traces;
-   research summaries;
-   self-critique;
-   simulation outcomes;
-   reasoning improvements;
-   user-approved preferences;
-   repeated successful behaviors.

Do NOT train every generated thought.

Generated content is noisy.

------------------------------------------------------------------------

# 17. Dataset Quality Gate

Before an item enters training:

``` text
candidate
 ↓
duplicate check
 ↓
quality score
 ↓
factuality check
 ↓
contradiction check
 ↓
provenance check
 ↓
synthetic-content ratio check
 ↓
training eligibility
```

Each example should include metadata:

``` json
{
  "source": "conversation|research|error|simulation",
  "confidence": 0.91,
  "verified": true,
  "quality": 0.88,
  "created_at": "...",
  "dataset_version": "0.4"
}
```

------------------------------------------------------------------------

# 18. Self-Training Architecture

The agent can train itself while idle.

But training must be **candidate-based**, not uncontrolled.

``` text
               IDLE DETECTOR
                     │
              enough resources?
                 /       \
               no         yes
               │           │
             sleep         ▼
                     freeze champion
                           │
                           ▼
                     collect data
                           │
                           ▼
                       curate
                           │
                           ▼
                     train adapter
                           │
                           ▼
                     run benchmarks
                           │
                ┌──────────┴──────────┐
                │                     │
              FAIL                   PASS
                │                     │
            discard              candidate model
                                      │
                                      ▼
                                shadow testing
                                      │
                                      ▼
                                   promote
```

The current champion is never destroyed.

------------------------------------------------------------------------

# 19. Idle Detection

Training may begin only when:

``` text
user inactive for configurable duration
AC power connected
battery above threshold
GPU temperature below threshold
VRAM available
RAM available
no interactive model request
no critical Windows process
```

Example defaults:

``` yaml
idle_minutes: 20
require_ac_power: true
min_battery_percent: 50
max_gpu_temperature_c: 78
min_free_ram_gb: 4
```

All configurable.

------------------------------------------------------------------------

# 20. Autonomous Thought Loop

The original source plan's recursive thought loop is retained, but
improved.

``` text
seed
 ↓
retrieve memories
 ↓
generate hypothesis
 ↓
critic analyzes it
 ↓
generate alternative
 ↓
compare
 ↓
select next research question
 ↓
store thought
```

Do not endlessly feed the previous output back into itself.

That causes drift and self-reinforcing errors.

Instead, each cycle should have a structured state.

------------------------------------------------------------------------

# 21. Thought Object

Store:

``` json
{
  "thought_id": "TH-001",
  "seed": "...",
  "hypothesis": "...",
  "counterarguments": [],
  "alternatives": [],
  "evidence": [],
  "confidence": 0.63,
  "status": "HYPOTHESIS",
  "next_question": "...",
  "timestamp": "..."
}
```

------------------------------------------------------------------------

# 22. Dream Engine

Dreams are autonomous simulations.

``` text
memory concepts
      +
random novelty
      +
unresolved questions
      ↓
dream seed
      ↓
scenario generation
      ↓
simulation
      ↓
reflection
      ↓
interesting insight
      ↓
hypothesis
      ↓
verification pipeline
```

Dream output is always tagged:

``` text
SIMULATION
```

It cannot directly become factual knowledge.

------------------------------------------------------------------------

# 23. Emotional State

Maintain a computational affect model:

``` json
{
  "valence": 0.35,
  "arousal": 0.20,
  "curiosity": 0.85,
  "uncertainty": 0.30,
  "confidence": 0.65,
  "frustration": 0.10,
  "social_attachment": 0.60
}
```

This is an internal behavioral model.

Do not represent it as proof of subjective consciousness.

------------------------------------------------------------------------

# 24. Self-Criticism

Every significant autonomous conclusion can go through:

``` text
MAIN
 ↓
CRITIC
 ↓
ALTERNATIVE
 ↓
VERIFIER
 ↓
FINAL
```

Critic prompts should actively search for:

-   unsupported assumptions;
-   circular reasoning;
-   hallucinations;
-   confirmation bias;
-   memory contamination;
-   simulation leakage;
-   overconfidence.

------------------------------------------------------------------------

# 25. Error Journal

Store every verified error.

``` json
{
  "id": "ERR-001",
  "question": "...",
  "wrong_answer": "...",
  "correct_answer": "...",
  "cause": "hallucination",
  "severity": "medium",
  "prevention": "verify before asserting",
  "evidence": []
}
```

Periodically cluster:

``` text
errors
 ↓
root-cause analysis
 ↓
patterns
 ↓
prevention rules
 ↓
training examples
```

------------------------------------------------------------------------

# 26. Multi-Agent System

Initially use one Dolphin model with multiple role prompts.

``` text
                 NOVA
                   │
       ┌───────────┼───────────┐
       ▼           ▼           ▼
   Researcher    Critic     Simulator
       │           │           │
       └───────────┼───────────┘
                   ▼
                Verifier
                   │
                   ▼
              Memory/Result
```

Avoid running all agents concurrently on 6 GB VRAM.

Use sequential execution:

``` text
research → unload/compact → critic → simulator → verifier
```

This protects resources.

------------------------------------------------------------------------

# 27. Tool System

Tools should be explicit.

``` python
TOOLS = {
    "calculator": ...,
    "read_file": ...,
    "write_file": ...,
    "search": ...,
    "shell": ...
}
```

Each tool needs:

-   schema;
-   permission;
-   timeout;
-   audit log;
-   resource limit;
-   confirmation policy.

For shell access, use a sandbox/workspace.

Do not give the model raw unrestricted command execution in the first
version.

------------------------------------------------------------------------

# 28. Autonomous OS Capability

Eventually, if desired:

``` text
AI
 ↓
tool request
 ↓
policy engine
 ↓
sandbox
 ↓
execute
 ↓
result
 ↓
AI
```

The policy engine can allow broad development operations while blocking
destructive system operations.

Example:

``` text
Allowed:
project files
tests
git
Python scripts
local build commands

Require confirmation:
deleting outside workspace
installing system software
changing security settings
network configuration
shutdown/reboot
```

------------------------------------------------------------------------

# 29. Self-Modification

The AI may modify:

-   prompts;
-   memory strategies;
-   datasets;
-   evaluation cases;
-   agent code candidates;
-   configuration candidates.

But changes must go through:

``` text
candidate
 ↓
tests
 ↓
evaluation
 ↓
diff review
 ↓
promotion
```

Never allow a background job to silently replace the whole application.

------------------------------------------------------------------------

# 30. Model Training

Use QLoRA.

Initial target:

``` text
base:
Dolphin3.0-Qwen2.5-3b

quantization:
4-bit

LoRA rank:
8 or 16

alpha:
16 or 32

dropout:
0.05

batch:
1

gradient accumulation:
adjust to VRAM

epochs:
1–3 initially

checkpoint:
frequent
```

Exact values must be determined experimentally.

------------------------------------------------------------------------

# 31. Training Data Balance

Avoid letting one data source dominate.

Example starting mixture:

``` text
30% high-quality conversations
20% reasoning
15% verified corrections
10% tool-use
10% emotional/context reasoning
10% research
5% simulations
```

These are starting points, not permanent truths.

The dataset builder should report distribution before every training
run.

------------------------------------------------------------------------

# 32. Synthetic Data Control

Autonomous self-training can create a dangerous feedback loop:

``` text
model output
 ↓
model trains on output
 ↓
new model
 ↓
new output
 ↓
train again
```

This can amplify errors and style collapse.

Therefore maintain:

``` text
human-originated data
verified external data
model-generated data
```

with provenance.

Do not allow synthetic data to recursively dominate the dataset.

Start with a strict synthetic-data cap, configurable in `training.yaml`.

------------------------------------------------------------------------

# 33. Training Promotion

A new adapter is promoted only if:

``` text
overall score improves
AND
factuality does not regress beyond threshold
AND
memory behavior does not regress
AND
simulation separation passes
AND
personality consistency passes
AND
no critical adversarial test fails
```

Otherwise:

``` text
candidate → discarded
champion → remains active
```

------------------------------------------------------------------------

# 34. Model Registry

Maintain:

``` text
models/
├── champion/
├── candidates/
└── archive/
```

Registry entry:

``` json
{
  "version": "nova-0.3.0",
  "base_model": "Dolphin3.0-Qwen2.5-3b",
  "dataset_version": "ds-0.7",
  "adapter": "...",
  "metrics": {
    "factuality": 0.91,
    "memory": 0.88,
    "reasoning": 0.84
  },
  "status": "champion"
}
```

------------------------------------------------------------------------

# 35. Evaluation Suite

Permanent tests:

## Conversation

-   naturalness
-   coherence
-   personality consistency
-   context retention

## Factuality

-   known answers
-   current facts
-   uncertainty

## Memory

-   remember
-   update
-   contradiction
-   irrelevant memory rejection

## Learning

-   correction
-   error recovery
-   knowledge consolidation

## Dreams

-   simulation tagging
-   reality separation

## Self-awareness

-   no invented experiences
-   uncertainty
-   model limitations

## Tool use

-   correct tool selection
-   invalid tool rejection
-   sandbox compliance

## Regression

Every new model must beat or match the champion.

------------------------------------------------------------------------

# 36. Metrics

Track:

``` text
Factual Accuracy
Hallucination Rate
Memory Precision
Memory Recall
Error Recovery
Simulation Separation
Personality Consistency
Reasoning Score
Tool Success Rate
Training Loss
Evaluation Score
Tokens/sec
VRAM
RAM
GPU Temperature
Idle Training Duration
```

------------------------------------------------------------------------

# 37. Resource Scheduler

Priority:

``` text
1. User interaction
2. Tool execution
3. Critical system tasks
4. Memory consolidation
5. Evaluation
6. Dreams
7. Dataset curation
8. Training
```

If the user starts chatting while training:

``` text
pause training
release resources
serve user
resume later
```

Training should be resumable from checkpoints.

------------------------------------------------------------------------

# 38. Daily Autonomous Cycle

When the user is away:

``` text
00:00 idle detected
00:10 memory consolidation
00:20 error analysis
00:30 thought experiments
01:00 dream generation
01:30 research/verification
02:00 dataset curation
02:30 evaluation
03:00 training if dataset threshold reached
04:00 candidate evaluation
05:00 promote/rollback
06:00 idle cycle ends
```

The actual scheduler should dynamically adapt to resource availability
instead of blindly following times.

------------------------------------------------------------------------

# 39. Prevent Infinite Loops

Every autonomous job needs:

-   maximum iterations;
-   maximum runtime;
-   maximum token budget;
-   maximum memory insertion;
-   cancellation support;
-   checkpointing.

Example:

``` yaml
thought:
  max_cycles: 5
  max_tokens: 4000

dream:
  max_cycles: 3
  max_tokens: 3000

training:
  max_runtime_minutes: 120
```

------------------------------------------------------------------------

# 40. Privacy

Local by default.

Do not commit:

``` text
.env
personal conversations
private files
credentials
tokens
database
model weights
private training datasets
```

Use `.gitignore`.

No external telemetry unless explicitly enabled.

------------------------------------------------------------------------

# 41. Development Phases

## Phase 0 --- Model

-   install Ollama;
-   verify NVIDIA GPU;
-   run Dolphin 3B;
-   benchmark VRAM;
-   verify chat.

## Phase 1 --- Agent Core

-   model provider abstraction;
-   identity;
-   FastAPI;
-   local UI/API.

## Phase 2 --- Memory

-   SQLite;
-   vector store;
-   retrieval;
-   consolidation.

## Phase 3 --- Learning

-   extraction;
-   confidence;
-   provenance;
-   contradiction;
-   errors.

## Phase 4 --- Autonomous Thought

-   scheduler;
-   thought loop;
-   self-critic.

## Phase 5 --- Dreams

-   dream generation;
-   simulation isolation;
-   consolidation.

## Phase 6 --- Multi-Agent

-   researcher;
-   critic;
-   simulator;
-   verifier.

## Phase 7 --- Dataset Builder

-   candidate generation;
-   quality filters;
-   provenance;
-   dataset versions.

## Phase 8 --- QLoRA

-   training pipeline;
-   checkpoints;
-   evaluation.

## Phase 9 --- Autonomous Idle Training

-   idle detector;
-   resource manager;
-   automatic training;
-   candidate evaluation;
-   promotion/rollback.

## Phase 10 --- Self-Improvement

-   code candidates;
-   prompt optimization;
-   benchmark evolution;
-   controlled configuration changes.

## Phase 11 --- Optional Embodiment

Only later:

``` text
camera
microphone
tactile sensors
IMU
world model
action planner
safety controller
robot
```

------------------------------------------------------------------------

# 42. Phase Completion Rule

Antigravity must not skip phases.

Each phase requires:

``` text
implementation
+
tests
+
documentation
+
actual execution
+
benchmark
+
known limitations
```

------------------------------------------------------------------------

# 43. First Milestone

The first successful milestone is NOT "AI trains itself."

It is:

``` text
RTX 3050
 ↓
Dolphin 3B
 ↓
local inference
 ↓
persistent agent process
 ↓
verified GPU acceleration
```

Then build upward.

------------------------------------------------------------------------

# 44. Important Engineering Principle

The system should become increasingly autonomous through **measured
feedback**, not through an uncontrolled recursive loop.

The desired evolution is:

``` text
more memory
      ↓
better context
      ↓
better reasoning
      ↓
better data
      ↓
better training
      ↓
better model
      ↓
better agent
```

But every arrow must be measurable.

------------------------------------------------------------------------

# 45. Final Target

The final local NOVA system should look like:

``` text
                         USER
                          │
                          ▼
                     NOVA CORE
                          │
        ┌─────────────────┼─────────────────┐
        ▼                 ▼                 ▼
     MEMORY           IDENTITY           EMOTION
        │                 │                 │
        └─────────────────┼─────────────────┘
                          ▼
                     DOLPHIN 3B
                          │
        ┌─────────────────┼─────────────────┐
        ▼                 ▼                 ▼
    RESEARCH            DREAMS           TOOLS
        │                 │                 │
        └─────────────────┼─────────────────┘
                          ▼
                     SELF-CRITIC
                          │
                          ▼
                     VERIFICATION
                          │
                          ▼
                    EXPERIENCE DB
                          │
                          ▼
                     DATASET CURATOR
                          │
                   IDLE DETECTION
                          │
                          ▼
                       QLoRA
                          │
                          ▼
                  CANDIDATE MODEL
                          │
                          ▼
                    EVALUATION
                    /          \
                  FAIL          PASS
                   │              │
                rollback       promote
                                  │
                                  ▼
                              NOVA N+1
```

------------------------------------------------------------------------

# 46. Definition of Success

NOVA succeeds when it can:

1.  operate completely locally;
2.  remember across restarts;
3.  form useful long-term memories;
4.  learn from verified experience;
5.  recognize its own mistakes;
6.  generate independent thought experiments;
7.  dream/simulate without confusing simulation with reality;
8.  research and critique its own ideas;
9.  create high-quality training data;
10. train a candidate adapter while idle;
11. objectively evaluate the candidate;
12. automatically keep the candidate only when it improves;
13. rollback regressions;
14. remain usable on RTX 3050 6 GB / 16 GB RAM;
15. remain observable and controllable by its owner.

------------------------------------------------------------------------

# 47. Core Philosophy

The project is not simply:

> "Run an uncensored chatbot."

It is:

> **Build a local artificial agent whose memory, experiences,
> simulations, mistakes and training history form a measurable
> developmental loop.**

The most important engineering feature is not the word "autonomous."

It is **controlled evolution with evidence**.
