# Architecture: Unified Orchestrator, Research Mission Runner & Interactive Dashboard

## 1. System Topology

```mermaid
graph TD
    CLI[Unified CLI 'nova'] --> Orchestrator[NovaOrchestrator]
    WebUI[Web / Dashboard Client] --> WS[FastAPI /api/v1/ws/telemetry]
    WS --> EventBus[EventBus Pub/Sub]
    
    Orchestrator --> EventBus
    Orchestrator --> Identity[IdentityManager]
    Orchestrator --> Memory[Hybrid Memory: SQLite + Vector]
    Orchestrator --> Tools[Capability-Based ToolRegistry]
    Orchestrator --> Models[ModelProvider: Ollama / Dolphin 3B]
    
    MissionRunner[ResearchMissionRunner] --> Orchestrator
    MissionRunner --> Sequential[SequentialCognitiveCoordinator]
    MissionRunner --> Tools
    MissionRunner --> ErrorJournal[ErrorJournal]
    MissionRunner --> DatasetCurator[DatasetCurator]
    
    BackupManager[MemoryBackupManager] --> Memory
```

---

## 2. EventBus Pub/Sub Architecture

The `EventBus` provides completely non-blocking, error-isolated broadcast of telemetry events across the entire runtime:
1. Components (Orchestrator, MissionRunner, Memory, Tools) publish structured `TelemetryEvent` instances.
2. Subscribers (WebSocket endpoints, Terminal HUD, file loggers) receive events asynchronously without blocking execution.
3. Listener exceptions are trapped and logged, ensuring no subscriber failure can destabilize core operations.

---

## 3. Autonomous Long-Horizon Research Mission Lifecycle

```mermaid
sequenceDiagram
    autonumber
    actor User as Researcher / User
    participant Runner as ResearchMissionRunner
    participant Tools as ToolRegistry (Sandboxed)
    participant Model as ModelProvider
    participant Memory as SQLiteMemoryEngine
    participant Curator as DatasetCurator

    User->>Runner: Submit Goal ("Investigate X")
    Runner->>Runner: Deconstruct Goal into MissionPlan (Steps 1..4)
    loop For each MissionStep
        Runner->>Tools: Run required tools (e.g. web_search, fs_read)
        Tools-->>Runner: Return sandboxed evidence
        Runner->>Model: Execute Cognitive Role Step
        Model-->>Runner: Return intermediate findings
    end
    Runner->>Model: Synthesize Final Research Report
    Model-->>Runner: Return Mission Synthesis
    Runner->>Memory: Store Synthesis in Semantic Memory
    opt Quality > 0.90
        Runner->>Curator: Submit Candidate Sample to Training Dataset
    end
    Runner-->>User: Emit MissionResult Report
```

---

## 4. Hardware & Safety Guardrails
- Memory backups use SQLite online backup API with SHA-256 integrity verification.
- Tool capabilities default to deny with strict workspace confinement.
- VRAM and memory bounds are strictly respected under the 6 GB RTX 3050 hardware envelope.
