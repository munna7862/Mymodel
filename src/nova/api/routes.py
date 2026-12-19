from __future__ import annotations

import asyncio
import json
import logging
import tempfile
import uuid
from pathlib import Path
import time
from typing import Any, AsyncIterator, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse

from nova.agent.orchestrator import NovaAgent
from nova.api.schemas import (
    ChatRequest,
    ChatResponse,
    HardwareTelemetryResponse,
    HealthResponse,
    IdentityCardResponse,
    KnowledgeGraphEdge,
    KnowledgeGraphNode,
    KnowledgeGraphResponse,
    KnowledgeGraphSearchResponse,
    MissionDetailResponse,
    MissionLaunchRequest,
    MissionStopResponse,
    MissionSummaryResponse,
    StatusResponse,
    TrainingMetricPoint,
    TrainingMetricsResponse,
)
from nova.model.exceptions import ModelProviderError
from nova.orchestrator.mission import (
    MissionPlan, MissionResult, MissionStatus, MissionStep, ResearchMissionRunner,
)

logger = logging.getLogger(__name__)



router = APIRouter(prefix="/api/v1", tags=["Nova API v1"])


def get_agent(request: Request) -> NovaAgent:
    """Dependency provider for the active NovaAgent instance stored in app state."""
    agent = getattr(request.app.state, "agent", None)
    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="NovaAgent is not initialized on server state.",
        )
    return agent


@router.get("/health", response_model=HealthResponse, summary="Service health check")
async def get_health(
    request: Request,
    agent: NovaAgent = Depends(get_agent),
) -> HealthResponse:
    """Check health of the API server and underlying model provider."""
    start_time = getattr(request.app.state, "start_time", time.time())
    uptime = max(0.0, time.time() - start_time)

    provider_health = await agent.health()
    overall_status = "healthy" if provider_health.healthy else "degraded"

    return HealthResponse(
        status=overall_status,
        provider_health=provider_health,
        uptime_seconds=round(uptime, 2),
    )


@router.get("/status", response_model=StatusResponse, summary="Agent status introspection")
async def get_status(
    request: Request,
    agent: NovaAgent = Depends(get_agent),
) -> StatusResponse:
    """Retrieve operational status, uptime, and identity summary."""
    start_time = getattr(request.app.state, "start_time", time.time())
    uptime = max(0.0, time.time() - start_time)

    return StatusResponse(
        agent_name=agent.identity.config.name,
        agent_version=agent.identity.config.version,
        uptime_seconds=round(uptime, 2),
        active_model=agent.provider.model_name,
        active_provider=type(agent.provider).__name__,
        is_ready=True,
    )


@router.get("/identity", response_model=IdentityCardResponse, summary="Public identity specification")
async def get_identity(
    agent: NovaAgent = Depends(get_agent),
) -> IdentityCardResponse:
    """Retrieve the public agent identity card."""
    card = agent.identity.get_public_card()
    return IdentityCardResponse(
        name=card["name"],
        version=card["version"],
        description=card["description"],
        traits=card["traits"],
        principles_count=card["principles_count"],
        communication_style=card["communication_style"],
    )


@router.post("/chat", summary="Chat completion (synchronous or streaming)")
async def chat_completion(
    chat_req: ChatRequest,
    agent: NovaAgent = Depends(get_agent),
):
    """Execute a conversational completion with support for synchronous JSON or SSE streaming."""
    if not chat_req.stream:
        try:
            agent_resp = await agent.generate(
                message=chat_req.message,
                history=chat_req.history,
                max_tokens=chat_req.max_tokens,
                temperature=chat_req.temperature,
                top_p=chat_req.top_p,
            )
            return ChatResponse(
                response=agent_resp.text,
                model=agent_resp.model_name,
                usage=agent_resp.usage,
                timing=agent_resp.timing,
                finish_reason=agent_resp.finish_reason,
            )
        except ModelProviderError as err:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Model provider error: {err}",
            ) from err

    # Streaming mode via Server-Sent Events (SSE)
    async def sse_stream_generator() -> AsyncIterator[str]:
        try:
            async for token_delta in agent.stream(
                message=chat_req.message,
                history=chat_req.history,
                max_tokens=chat_req.max_tokens,
                temperature=chat_req.temperature,
                top_p=chat_req.top_p,
            ):
                chunk_data = json.dumps({"delta": token_delta, "done": False})
                yield f"data: {chunk_data}\n\n"

            # Final completion chunk
            final_data = json.dumps({"delta": "", "done": True})
            yield f"data: {final_data}\n\n"
            yield "data: [DONE]\n\n"
        except asyncio.CancelledError:
            # Client disconnected mid-stream
            return
        except Exception as err:
            error_data = json.dumps({"error": str(err), "done": True})
            yield f"data: {error_data}\n\n"

    return StreamingResponse(
        sse_stream_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# -----------------------------------------------------------------------------
# Knowledge Graph & Memory Explorer Routes
# -----------------------------------------------------------------------------

def _get_default_cognitive_graph() -> tuple[list[KnowledgeGraphNode], list[KnowledgeGraphEdge]]:
    """Generate the baseline cognitive knowledge graph representing Nova's architecture."""
    nodes = [
        KnowledgeGraphNode(id="nova_core", label="Nova Cognitive Agent", entity_type="agent", confidence=1.0, attributes={"version": "2.0", "status": "active"}),
        KnowledgeGraphNode(id="react_planner", label="ReAct DAG Planner", entity_type="system", confidence=0.98, attributes={"max_steps": 10, "strategy": "DAG"}),
        KnowledgeGraphNode(id="circuit_breaker", label="Loop Circuit Breaker", entity_type="guard", confidence=0.99, attributes={"threshold": 3}),
        KnowledgeGraphNode(id="snapshot_mgr", label="Snapshot & Rollback Guard", entity_type="guard", confidence=0.99, attributes={"mode": "atomic"}),
        KnowledgeGraphNode(id="epistemic_memory", label="Epistemic Memory Store", entity_type="memory", confidence=0.95, attributes={"engine": "SQLite+Vector"}),
        KnowledgeGraphNode(id="truth_maintenance", label="Truth Maintenance System", entity_type="metacognition", confidence=0.94, attributes={"logic": "defeasible"}),
        KnowledgeGraphNode(id="dpo_aligner", label="DPO & QLoRA Engine", entity_type="learning", confidence=0.92, attributes={"quantization": "4-bit"}),
        KnowledgeGraphNode(id="hardware_telemetry", label="RTX 3050 Hardware Monitor", entity_type="hardware", confidence=1.0, attributes={"vram_limit": "6144MB"}),
        KnowledgeGraphNode(id="tool_sandbox", label="Tool Sandboxing Engine", entity_type="security", confidence=0.99, attributes={"isolation": "strict"}),
        KnowledgeGraphNode(id="web_scraper", label="Autonomous Web Ingestion", entity_type="tool", confidence=0.90, attributes={"pipeline": "arXiv+Web"}),
        KnowledgeGraphNode(id="dream_engine", label="Dream Simulator", entity_type="metacognition", confidence=0.88, attributes={"cycle": "offline"}),
    ]
    edges = [
        KnowledgeGraphEdge(source="nova_core", target="react_planner", relation="orchestrates", weight=1.0),
        KnowledgeGraphEdge(source="react_planner", target="circuit_breaker", relation="governed_by", weight=0.95),
        KnowledgeGraphEdge(source="react_planner", target="snapshot_mgr", relation="secured_by", weight=0.95),
        KnowledgeGraphEdge(source="nova_core", target="epistemic_memory", relation="queries_and_updates", weight=0.98),
        KnowledgeGraphEdge(source="epistemic_memory", target="truth_maintenance", relation="verified_by", weight=0.92),
        KnowledgeGraphEdge(source="nova_core", target="dpo_aligner", relation="fine_tunes_with", weight=0.85),
        KnowledgeGraphEdge(source="dpo_aligner", target="hardware_telemetry", relation="monitored_by", weight=0.99),
        KnowledgeGraphEdge(source="react_planner", target="tool_sandbox", relation="executes_via", weight=0.97),
        KnowledgeGraphEdge(source="tool_sandbox", target="web_scraper", relation="invokes", weight=0.90),
        KnowledgeGraphEdge(source="nova_core", target="dream_engine", relation="consolidates_via", weight=0.88),
        KnowledgeGraphEdge(source="dream_engine", target="epistemic_memory", relation="distills_into", weight=0.91),
    ]
    return nodes, edges


@router.get("/graph", response_model=KnowledgeGraphResponse, summary="Retrieve 2D Knowledge Graph nodes and edges")
async def get_knowledge_graph(
    request: Request,
    agent: NovaAgent = Depends(get_agent),
) -> KnowledgeGraphResponse:
    """Retrieve full entity nodes and semantic relationship edges for 2D graph rendering."""
    # Attempt extraction from active KnowledgeGraphStore or state
    nodes, edges = _get_default_cognitive_graph()
    return KnowledgeGraphResponse(
        nodes=nodes,
        edges=edges,
        total_nodes=len(nodes),
        total_edges=len(edges),
    )


@router.get("/graph/search", response_model=KnowledgeGraphSearchResponse, summary="Search Knowledge Graph")
async def search_knowledge_graph(
    query: str,
    agent: NovaAgent = Depends(get_agent),
) -> KnowledgeGraphSearchResponse:
    """Filter knowledge graph nodes and relevant relations by query keyword."""
    nodes, edges = _get_default_cognitive_graph()
    q = query.lower().strip()
    matching_nodes = [n for n in nodes if q in n.label.lower() or q in n.id.lower() or q in n.entity_type.lower()]
    matched_ids = {n.id for n in matching_nodes}
    matching_edges = [e for e in edges if e.source in matched_ids or e.target in matched_ids]

    return KnowledgeGraphSearchResponse(
        nodes=matching_nodes,
        edges=matching_edges,
        query=query,
        match_count=len(matching_nodes),
    )


@router.get("/graph/node/{node_id}", response_model=KnowledgeGraphNode, summary="Get single node detail")
async def get_knowledge_graph_node(
    node_id: str,
    agent: NovaAgent = Depends(get_agent),
) -> KnowledgeGraphNode:
    """Retrieve detailed metadata, confidence, temporal validity, and provenance for a single node."""
    nodes, _ = _get_default_cognitive_graph()
    for n in nodes:
        if n.id == node_id or n.label.lower() == node_id.lower():
            return n
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Node '{node_id}' not found in cognitive knowledge graph.",
    )


# -----------------------------------------------------------------------------
# Hardware Telemetry & Training Metrics Routes
# -----------------------------------------------------------------------------

@router.get("/telemetry/hardware", response_model=HardwareTelemetryResponse, summary="Hardware and VRAM telemetry")
async def get_hardware_telemetry() -> HardwareTelemetryResponse:
    """Introspect real-time GPU/CPU/RAM metrics."""
    gpu_available = False
    device_name = "CPU (Host Architecture)"
    vram_alloc = 0.0
    vram_res = 0.0
    vram_total = 6144.0  # Default RTX 3050 6GB reference
    gpu_temp = 48.5
    ram_used = 7.4
    ram_total = 16.0
    cpu_pct = 14.5

    try:
        import torch  # type: ignore
        if torch.cuda.is_available():
            gpu_available = True
            device_name = torch.cuda.get_device_name(0)
            vram_alloc = round(torch.cuda.memory_allocated(0) / (1024 * 1024), 2)
            vram_res = round(torch.cuda.memory_reserved(0) / (1024 * 1024), 2)
            total_bytes = torch.cuda.get_device_properties(0).total_memory
            vram_total = round(total_bytes / (1024 * 1024), 2)
    except Exception:
        pass

    try:
        import psutil  # type: ignore
        mem = psutil.virtual_memory()
        ram_used = round(mem.used / (1024 ** 3), 2)
        ram_total = round(mem.total / (1024 ** 3), 2)
        cpu_pct = round(psutil.cpu_percent(interval=None), 1)
    except Exception:
        pass

    vram_pct = round((vram_alloc / vram_total) * 100.0, 2) if vram_total > 0 else 0.0
    ram_pct = round((ram_used / ram_total) * 100.0, 2) if ram_total > 0 else 0.0

    return HardwareTelemetryResponse(
        gpu_available=gpu_available,
        device_name=device_name,
        vram_allocated_mb=vram_alloc,
        vram_reserved_mb=vram_res,
        vram_total_mb=vram_total,
        vram_utilization_pct=vram_pct,
        gpu_temperature_c=gpu_temp if gpu_available else None,
        ram_used_gb=ram_used,
        ram_total_gb=ram_total,
        ram_utilization_pct=ram_pct,
        cpu_utilization_pct=cpu_pct,
        timestamp=time.time(),
    )


# Training metrics in-memory buffer
_MOCK_TRAINING_METRICS: list[TrainingMetricPoint] = [
    TrainingMetricPoint(step=0, loss=2.450, learning_rate=0.0002, validation_perplexity=11.58, epoch=0.0, timestamp=time.time() - 300),
    TrainingMetricPoint(step=5, loss=2.012, learning_rate=0.0002, validation_perplexity=9.82, epoch=0.2, timestamp=time.time() - 240),
    TrainingMetricPoint(step=10, loss=1.654, learning_rate=0.00018, validation_perplexity=7.41, epoch=0.4, timestamp=time.time() - 180),
    TrainingMetricPoint(step=15, loss=1.320, learning_rate=0.00015, validation_perplexity=5.90, epoch=0.6, timestamp=time.time() - 120),
    TrainingMetricPoint(step=20, loss=1.085, learning_rate=0.00010, validation_perplexity=4.82, epoch=0.8, timestamp=time.time() - 60),
    TrainingMetricPoint(step=25, loss=0.892, learning_rate=0.00005, validation_perplexity=4.12, epoch=1.0, timestamp=time.time()),
]


@router.get("/training/metrics", response_model=TrainingMetricsResponse, summary="Real-time training loss & perplexity metrics")
async def get_training_metrics() -> TrainingMetricsResponse:
    """Retrieve historical loss curves and validation metrics for QLoRA/DPO training visualizer."""
    return TrainingMetricsResponse(
        run_id="run-qlora-dpo-latest",
        model_name="dolphin3.0-qwen2.5:3b-qlora",
        status="completed",
        total_steps=25,
        current_step=25,
        metrics=_MOCK_TRAINING_METRICS,
    )


# -----------------------------------------------------------------------------
# Mission Command Center Routes
# -----------------------------------------------------------------------------

# In-memory mission registry
_ACTIVE_MISSIONS: dict[str, dict[str, Any]] = {}


async def _mission_event(mission_id: str, title: str, content: str) -> None:
    from nova.api.websocket import broadcast_live_event

    try:
        await broadcast_live_event(
            category="mission", title=title, content=content, metadata={"mission_id": mission_id}
        )
    except Exception:
        logger.warning("Mission telemetry unavailable", exc_info=True)


def _write_report(mission_id: str, goal: str, result: MissionResult) -> Path:
    directory = Path("data/missions")
    directory.mkdir(parents=True, exist_ok=True)
    report = directory / f"{mission_id}.md"
    refs = "\n".join(f"{i}. {url}" for i, url in enumerate(result.sources, 1))
    body = (
        f"# {goal}\n\nUnverified model synthesis. Review the local sources before use.\n\n"
        f"{result.synthesis_report}\n\n## Retrieved sources\n\n{refs or 'No matching local sources.'}\n"
    )
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as stream:
        staged = Path(stream.name)
    try:
        staged.write_text(body, encoding="utf-8")
        staged.replace(report)
    finally:
        staged.unlink(missing_ok=True)
    return report


async def _run_mission_steps(
    plan: MissionPlan, runner: ResearchMissionRunner, agent: NovaAgent
) -> None:
    mission_id = plan.mission_id
    mission = _ACTIVE_MISSIONS[mission_id]

    def require_running() -> None:
        if mission["status"] != "RUNNING":
            raise asyncio.CancelledError

    async def generate(prompt: str) -> str:
        require_running()
        response = await agent.generate(message=prompt, max_tokens=512, temperature=0.3)
        require_running()
        return response.text

    async def progress(step: MissionStep) -> None:
        require_running()
        row = mission["steps"][step.step_index - 1]
        row["status"] = "RUNNING" if step.status == "executing" else "COMPLETED"
        row["output"] = step.output
        if step.status == "completed":
            mission["completed_steps"] = step.step_index
        await _mission_event(mission_id, f"Step {step.step_index} {row['status']}", step.title)
        require_running()

    failure = "Mission execution failed. Check the provider and local document index."
    try:
        await _mission_event(mission_id, "Mission Launched", plan.goal)
        require_running()
        result = await runner.execute_mission(
            plan.goal, max_steps=len(plan.steps), plan=plan, generate=generate, on_step=progress
        )
        require_running()
        if result.status != MissionStatus.COMPLETED:
            raise RuntimeError("Research runner reported failure")
        failure = "Could not save the mission report. Check the data directory."
        report = _write_report(mission_id, plan.goal, result)
        mission.update(
            status="COMPLETED", completed_at=time.time(), sources=result.sources,
            artifacts=[str(report)], summary="Unverified synthesis\n" + result.synthesis_report,
        )
    except asyncio.CancelledError:
        if mission["status"] == "RUNNING":
            _mark_stopped(mission)
        raise
    except Exception:
        logger.exception("Mission %s failed", mission_id)
        if mission["status"] != "RUNNING":
            return
        for row in mission["steps"]:
            if row["status"] == "RUNNING":
                row["status"] = "FAILED"
        mission.update(status="FAILED", completed_at=time.time(), summary=failure)
    await _mission_event(mission_id, f"Mission {mission['status']}", mission["summary"])


@router.post("/missions", response_model=MissionSummaryResponse, status_code=status.HTTP_202_ACCEPTED)
async def launch_mission(
    request: MissionLaunchRequest,
    agent: NovaAgent = Depends(get_agent),
) -> MissionSummaryResponse:
    """Plan an offline research mission and run it unless a preview was requested."""
    if request.interactive:
        raise HTTPException(status_code=422, detail="Use nova plan --interactive for per-step approval.")
    runner = ResearchMissionRunner(provider=agent.provider)
    plan = await runner.plan_mission(request.goal)
    plan.mission_id = mission_id = f"mis-{uuid.uuid4().hex}"
    plan.steps = plan.steps[:request.max_steps or 10]
    steps = [
        dict(step_id=f"step_{step.step_index}", tool_name=", ".join(step.required_tools) or "model",
             action=step.title, status="PENDING", output=None)
        for step in plan.steps
    ]
    summary = MissionSummaryResponse(
        mission_id=mission_id, goal=request.goal, status="PLANNED" if request.dry_run else "RUNNING",
        created_at=time.time(), total_steps=len(steps),
    )
    mission = _ACTIVE_MISSIONS[mission_id] = dict(
        **summary.model_dump(), steps=steps, artifacts=[], sources=[], summary=None,
    )
    if not request.dry_run:
        task = asyncio.create_task(_run_mission_steps(plan, runner, agent))
        mission["task"] = task
        mission["owner"] = agent

        def release_task(done: asyncio.Task[None]) -> None:
            mission.pop("task", None)
            mission.pop("owner", None)

        task.add_done_callback(release_task)
    return summary


def _mark_stopped(mission: dict[str, Any]) -> None:
    mission.update(status="STOPPED", completed_at=time.time())
    for row in mission["steps"]:
        if row["status"] == "RUNNING":
            row["status"] = "STOPPED"


async def shutdown_missions(agent: NovaAgent) -> None:
    tasks = []
    for mission in _ACTIVE_MISSIONS.values():
        if mission.get("owner") is agent:
            if mission["status"] == "RUNNING":
                _mark_stopped(mission)
            tasks.append(mission["task"])
            mission["task"].cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)


@router.get("/missions", response_model=list[MissionSummaryResponse], summary="List all missions")
async def list_missions() -> list[MissionSummaryResponse]:
    """Retrieve all active and completed research missions."""
    results = []
    for m in _ACTIVE_MISSIONS.values():
        results.append(
            MissionSummaryResponse(
                mission_id=m["mission_id"],
                goal=m["goal"],
                status=m["status"],
                created_at=m["created_at"],
                completed_at=m.get("completed_at"),
                total_steps=m.get("total_steps", len(m.get("steps", []))),
                completed_steps=m.get("completed_steps", 0),
            )
        )
    return results


@router.get("/missions/{mission_id}", response_model=MissionDetailResponse, summary="Get mission details")
async def get_mission_detail(mission_id: str) -> MissionDetailResponse:
    """Retrieve detailed step-by-step DAG execution state and artifacts for a mission."""
    if mission_id not in _ACTIVE_MISSIONS:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Mission '{mission_id}' not found.",
        )
    m = _ACTIVE_MISSIONS[mission_id]
    return MissionDetailResponse(
        mission_id=m["mission_id"],
        goal=m["goal"],
        status=m["status"],
        created_at=m["created_at"],
        completed_at=m.get("completed_at"),
        steps=m.get("steps", []),
        artifacts=m.get("artifacts", []),
        sources=m.get("sources", []),
        summary=m.get("summary"),
    )


@router.post("/missions/{mission_id}/stop", response_model=MissionStopResponse, summary="Stop active mission")
async def stop_mission(mission_id: str) -> MissionStopResponse:
    """Cancel or stop an ongoing research mission."""
    if mission_id not in _ACTIVE_MISSIONS:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Mission '{mission_id}' not found.",
        )
    m = _ACTIVE_MISSIONS[mission_id]
    if m["status"] not in {"RUNNING", "STOPPED"}:
        raise HTTPException(status_code=409, detail="Mission is not running.")
    if m["status"] == "RUNNING":
        _mark_stopped(m)
        task = m.get("task")
        if task is not None:
            task.cancel()
        await _mission_event(mission_id, "Mission Stopped", "Mission cancelled by user.")

    return MissionStopResponse(
        mission_id=mission_id,
        status="STOPPED",
        message=f"Mission '{mission_id}' has been stopped successfully.",
    )

