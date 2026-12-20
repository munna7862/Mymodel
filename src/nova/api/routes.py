from __future__ import annotations

import asyncio
import json
import logging
import tempfile
import uuid
from datetime import datetime
from pathlib import Path
import time
from typing import Annotated, Any, AsyncIterator, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from starlette.datastructures import State

from nova.agent.orchestrator import NovaAgent
from nova.api.recall import local_chat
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
from nova.api.websocket import LiveBroadcastHub, live_hub
from nova.memory.recall import RecallReport, local_provider
from nova.model.mock import MockProvider
from nova.ui.research_report import plain, render_evidence, render_web
from nova.search.live import WebTrace
from nova.model.exceptions import ModelProviderError
from nova.scheduler.maintenance import Status as MaintenanceStatus, status as maintenance_status
from nova.scheduler.resource_manager import HardwareTelemetryCollector
from nova.orchestrator.mission import (
    MissionPlan, MissionResult, MissionStatus, MissionStep, ResearchMissionRunner, save_verified,
)

logger = logging.getLogger(__name__)



router = APIRouter(prefix="/api/v1", tags=["Nova API v1"])


@router.get("/maintenance", response_model=MaintenanceStatus)
def read_maintenance(request: Request) -> MaintenanceStatus:
    """Read the local worker's last cycle and outcomes without launching work."""
    if not local_chat(request):
        raise HTTPException(status_code=403, detail="Maintenance reports require a local same-origin client.")
    try:
        return maintenance_status()
    except Exception:
        raise HTTPException(status_code=503, detail="Maintenance report unavailable.") from None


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
        web_engine=None if isinstance(agent.provider, MockProvider) else getattr(
            getattr(request.app.state, "web_research", None), "engine", None
        ),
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
    request: Request,
    agent: NovaAgent = Depends(get_agent),
):
    """Execute a conversational completion with support for synchronous JSON or SSE streaming."""
    research = await agent.research_context(
        chat_req.message, chat_req.history, enabled=chat_req.use_memory and local_chat(request),
    )
    if not chat_req.stream:
        try:
            agent_resp = await agent.generate(
                message=chat_req.message,
                history=chat_req.history,
                max_tokens=chat_req.max_tokens,
                temperature=chat_req.temperature,
                top_p=chat_req.top_p,
                research=research,
            )
            return ChatResponse(
                response=agent_resp.text,
                recall=research,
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
                research=research,
            ):
                chunk_data = json.dumps({"delta": token_delta, "done": False})
                yield f"data: {chunk_data}\n\n"

            # Final completion chunk
            final_data = json.dumps({"delta": "", "done": True, "recall": research.model_dump(mode="json")})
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

async def _graph_data(request: Request) -> tuple[list[KnowledgeGraphNode], list[KnowledgeGraphEdge]]:
    graph = await request.app.state.graph_store.to_networkx_graph()
    nodes = [
        KnowledgeGraphNode(
            id=attrs["id"], label=name, entity_type=attrs["entity_type"],
            attributes=attrs["properties"], confidence=None,
        )
        for name, attrs in graph.nodes(data=True) if "id" in attrs
    ]
    ids = {node.label: node.id for node in nodes}
    edges = [
        KnowledgeGraphEdge(
            source=ids[source], target=ids[target], relation=attrs["predicate"],
            weight=attrs["weight"], attributes={"confidence": attrs["confidence"]},
        )
        for source, target, attrs in graph.edges(data=True)
        if source in ids and target in ids
    ]
    return nodes, edges


@router.get("/graph", response_model=KnowledgeGraphResponse, summary="Retrieve 2D Knowledge Graph nodes and edges")
async def get_knowledge_graph(
    request: Request,
    agent: NovaAgent = Depends(get_agent),
) -> KnowledgeGraphResponse:
    """Retrieve full entity nodes and semantic relationship edges for 2D graph rendering."""
    nodes, edges = await _graph_data(request)
    return KnowledgeGraphResponse(
        nodes=nodes,
        edges=edges,
        total_nodes=len(nodes),
        total_edges=len(edges),
    )


@router.get("/graph/search", response_model=KnowledgeGraphSearchResponse, summary="Search Knowledge Graph")
async def search_knowledge_graph(
    request: Request,
    query: str,
    agent: NovaAgent = Depends(get_agent),
) -> KnowledgeGraphSearchResponse:
    """Filter knowledge graph nodes and relevant relations by query keyword."""
    nodes, edges = await _graph_data(request)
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
    request: Request,
    node_id: str,
    agent: NovaAgent = Depends(get_agent),
) -> KnowledgeGraphNode:
    """Retrieve detailed metadata, confidence, temporal validity, and provenance for a single node."""
    nodes, _ = await _graph_data(request)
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
def get_hardware_telemetry() -> HardwareTelemetryResponse:
    """Use a worker thread for the bounded GPU probe."""
    sample = HardwareTelemetryCollector().collect()
    total = sample.gpu_vram_total_gb
    free = sample.gpu_vram_free_gb
    used = min(total, max(0.0, total - free)) if total and free is not None else None
    return HardwareTelemetryResponse(
        gpu_available=sample.gpu_available,
        device_name="GPU 0" if sample.gpu_available else "CPU",
        vram_allocated_mb=used * 1024 if used is not None else None,
        vram_reserved_mb=None,
        vram_total_mb=total * 1024 if total else None,
        vram_utilization_pct=round(100 * used / total, 2) if total and used is not None else None,
        gpu_temperature_c=sample.gpu_temp_celsius,
        ram_used_gb=round(sample.total_ram_gb - sample.free_ram_gb, 2),
        ram_total_gb=round(sample.total_ram_gb, 2),
        ram_utilization_pct=sample.ram_percent,
        cpu_utilization_pct=sample.cpu_percent,
        timestamp=time.time(),
    )


def _read_training_run(path: Path) -> TrainingMetricsResponse:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if path.name == "training_metrics.json":
        config = json.loads((path.parent / "adapter_config.json").read_text(encoding="utf-8"))
        history = raw
        run_id, model = config["candidate_id"], config["base_model"]
        status = "completed"
    else:
        history = raw["loss_history"]
        run_id, model = raw["run_id"], raw["base_model_name_or_path"]
        status = raw["status"].lower()
    points = [
        TrainingMetricPoint(
            step=row["step"], loss=row["loss"], learning_rate=row.get("learning_rate"),
            epoch=row.get("epoch"), validation_perplexity=row.get("validation_perplexity"),
            timestamp=datetime.fromisoformat(row["timestamp_utc"]).timestamp()
            if row.get("timestamp_utc") else None,
        )
        for row in history
    ]
    step = max((point.step for point in points), default=0)
    return TrainingMetricsResponse(
        run_id=run_id, model_name=model, status=status, simulated=True,
        total_steps=step, current_step=step, metrics=points,
    )


@router.get("/training/metrics", response_model=TrainingMetricsResponse)
def get_training_metrics() -> TrainingMetricsResponse:
    """Read the latest saved simulation. An absent or incomplete run has no curve."""
    runs = [
        *Path("models/candidates").glob("*/training_run_manifest.json"),
        *Path("models/dpo_adapter").glob("*/training_metrics.json"),
    ]
    if runs:
        try:
            return _read_training_run(max(runs, key=lambda path: path.stat().st_mtime_ns))
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            logger.warning("Could not read latest training metrics", exc_info=True)
    return TrainingMetricsResponse(
        run_id=None, model_name=None, status="unavailable" if runs else "idle",
        total_steps=0, current_step=0, metrics=[],
    )


# -----------------------------------------------------------------------------
# Mission Command Center Routes
# -----------------------------------------------------------------------------

# HTTP handlers use the application's registry. Direct Python callers have
# no ASGI request and use the standalone registry.
MissionRecords = dict[str, dict[str, Any]]
_ACTIVE_MISSIONS: MissionRecords = {}


def _app_state(request: Request) -> State:
    return request.app.state


MissionState = Annotated[State | None, Depends(_app_state)]


def _records(state: State | None) -> MissionRecords:
    return state.missions if state is not None else _ACTIVE_MISSIONS


async def _mission_event(hub: LiveBroadcastHub, mission_id: str, title: str, content: str) -> None:
    from nova.api.websocket import broadcast_live_event

    try:
        await broadcast_live_event(
            category="mission", title=title, content=content, metadata={"mission_id": mission_id}, hub=hub
        )
    except Exception:
        logger.warning("Mission telemetry unavailable", exc_info=True)


def _write_report(mission_id: str, goal: str, result: MissionResult, label: str) -> Path:
    directory = Path("data/missions")
    directory.mkdir(parents=True, exist_ok=True)
    report = directory / f"{mission_id}.md"
    evidence = render_evidence(result.verification) if result.verification else "No evidence report."
    # Literal blocks prevent Markdown links, HTML or headings in untrusted data.
    content = f"{plain(goal)}\n{label}\n\n{evidence}"
    if result.web:
        content += "\n\n" + render_web(result.web)
    body = "# Research mission\n\n" + "".join(f"    {line}\n" for line in content.splitlines())
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as stream:
        staged = Path(stream.name)
    try:
        staged.write_text(body, encoding="utf-8")
        staged.replace(report)
    finally:
        staged.unlink(missing_ok=True)
    return report


async def _run_mission_steps(
    plan: MissionPlan, runner: ResearchMissionRunner, agent: NovaAgent,
    mission: dict[str, Any], hub: LiveBroadcastHub,
) -> None:
    mission_id = plan.mission_id
    label = "Simulated response (mock provider)" if isinstance(agent.provider, MockProvider) else "Local research"
    if mission.get("web") is not None:
        label = "Web-enabled research"

    def require_running() -> None:
        if mission["status"] != "RUNNING":
            raise asyncio.CancelledError

    async def generate(prompt: str) -> str:
        require_running()
        # Research missions must establish their own evidence independently of past answers.
        response = await agent.generate(message=prompt, max_tokens=512, temperature=0.3,
                                        research=RecallReport(status="disabled"))
        require_running()
        return response.text

    async def progress(step: MissionStep) -> None:
        require_running()
        row = mission["steps"][step.step_index - 1]
        row["status"] = "RUNNING" if step.status == "executing" else "COMPLETED"
        row["output"] = step.output
        if step.status == "completed":
            mission["completed_steps"] = step.step_index
        if not mission.get("private"):
            await _mission_event(hub, mission_id, f"Step {step.step_index} {row['status']}", step.title)
        require_running()

    failure = "Mission execution failed. Check the provider and local document index."
    try:
        if not mission.get("private"):
            await _mission_event(hub, mission_id, "Mission Launched", plan.goal)
        require_running()
        result = await runner.execute_mission(
            plan.goal, max_steps=len(plan.steps), plan=plan, generate=generate, on_step=progress,
            web_trace=mission.get("web"), refresh=mission.get("refresh", False),
        )
        require_running()
        if result.status != MissionStatus.COMPLETED:
            raise RuntimeError("Research runner reported failure")
        failure = "Could not save the mission report. Check the data directory."
        report = _write_report(mission_id, plan.goal, result, label)
        verification = result.verification
        answer = verification.answer() if verification else "No verified conclusions."
        mission.update(
            status="FINALIZING", sources=result.sources,
            artifacts=[str(report)], summary=label + "\n" + answer, verification=verification,
        )
        # Commit only after successful publication. A stopped or failed mission never learns.
        try:
            mission["memories_saved"] = await save_verified(result)
            mission["changes"] = result.changes
        except Exception:
            logger.exception("Could not persist research conclusions")
            mission["summary"] += "\nVerified memory could not be saved."
        mission.update(status="COMPLETED", completed_at=time.time())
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
    if not mission.get("private"):
        await _mission_event(hub, mission_id, f"Mission {mission['status']}", mission["summary"])


@router.post("/missions", response_model=MissionSummaryResponse, status_code=status.HTTP_202_ACCEPTED)
async def launch_mission(
    request: MissionLaunchRequest,
    agent: NovaAgent = Depends(get_agent),
    state: MissionState = None,
    http_request: Request = None,
) -> MissionSummaryResponse:
    """Plan a local-first research mission and run it unless a preview was requested."""
    private = request.refresh or request.from_chat
    if private and not local_provider(agent.provider):
        raise HTTPException(status_code=403, detail="Private research requires a local model.")
    if private and http_request is not None and not local_chat(http_request):
        raise HTTPException(status_code=403, detail="Private research requires a local, same-origin client.")
    if request.interactive:
        raise HTTPException(status_code=422, detail="Use nova plan --interactive for per-step approval.")
    web = None
    if request.online:
        web = getattr(state, "web_research", None)
        if web is None or isinstance(agent.provider, MockProvider):
            raise HTTPException(status_code=403, detail="Live research requires an enabled server and real model.")
        if http_request is not None:
            origin = http_request.headers.get("origin")
            if origin and origin != f"{http_request.url.scheme}://{http_request.url.netloc}":
                raise HTTPException(status_code=403, detail="Cross-origin live research is disabled.")
        if not request.dry_run and any(
            m.get("web") and m["status"] in {"RUNNING", "FINALIZING"} for m in _records(state).values()
        ):
            raise HTTPException(status_code=409, detail="Another live research mission is running.")
    runner = ResearchMissionRunner(provider=agent.provider, web=web)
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
    mission = _records(state)[mission_id] = dict(
        **summary.model_dump(), refresh=request.refresh, private=private, steps=steps, artifacts=[], sources=[], summary=None,
        web=WebTrace(engine=web.engine) if web is not None else None,
    )
    if not request.dry_run:
        hub = state.live_hub if state is not None else live_hub
        task = asyncio.create_task(_run_mission_steps(plan, runner, agent, mission, hub))
        mission["task"] = task

        def release_task(done: asyncio.Task[None]) -> None:
            mission.pop("task", None)

        task.add_done_callback(release_task)
    return summary


def _mark_stopped(mission: dict[str, Any]) -> None:
    mission.update(status="STOPPED", completed_at=time.time())
    for row in mission["steps"]:
        if row["status"] == "RUNNING":
            row["status"] = "STOPPED"


async def shutdown_missions(missions: MissionRecords) -> None:
    tasks = []
    for mission in missions.values():
        task = mission.get("task")
        if task is not None:
            if mission["status"] == "RUNNING":
                _mark_stopped(mission)
            tasks.append(task)
            if mission["status"] != "FINALIZING":
                task.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)


def _visible(mission: dict[str, Any], request: Request | None) -> bool:
    return not mission.get("private") or request is None or local_chat(request)


@router.get("/missions", response_model=list[MissionSummaryResponse], summary="List all missions")
async def list_missions(state: MissionState = None, http_request: Request = None) -> list[MissionSummaryResponse]:
    """Retrieve all active and completed research missions."""
    results = []
    for m in _records(state).values():
        if not _visible(m, http_request):
            continue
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
async def get_mission_detail(mission_id: str, state: MissionState = None, http_request: Request = None) -> MissionDetailResponse:
    """Retrieve detailed step-by-step DAG execution state and artifacts for a mission."""
    missions = _records(state)
    if mission_id not in missions or not _visible(missions[mission_id], http_request):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Mission '{mission_id}' not found.",
        )
    m = missions[mission_id]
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
        refresh=m.get("refresh", False), changes=m.get("changes"),
        verification=m.get("verification"), memories_saved=m.get("memories_saved"), web=m.get("web"),
    )


@router.post("/missions/{mission_id}/stop", response_model=MissionStopResponse, summary="Stop active mission")
async def stop_mission(mission_id: str, state: MissionState = None, http_request: Request = None) -> MissionStopResponse:
    """Cancel or stop an ongoing research mission."""
    missions = _records(state)
    if mission_id not in missions or not _visible(missions[mission_id], http_request):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Mission '{mission_id}' not found.",
        )
    m = missions[mission_id]
    if m["status"] not in {"RUNNING", "STOPPED"}:
        raise HTTPException(status_code=409, detail="Mission is not running.")
    if m["status"] == "RUNNING":
        _mark_stopped(m)
        task = m.get("task")
        if task is not None:
            task.cancel()
        hub = state.live_hub if state is not None else live_hub
        if not m.get("private"):
            await _mission_event(hub, mission_id, "Mission Stopped", "Mission cancelled by user.")

    return MissionStopResponse(
        mission_id=mission_id,
        status="STOPPED",
        message=f"Mission '{mission_id}' has been stopped successfully.",
    )

