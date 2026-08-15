"""REST API routes for Project NOVA."""

import asyncio
import json
import time
from typing import AsyncIterator, Optional
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse

from nova.agent.orchestrator import NovaAgent
from nova.api.schemas import (
    ChatRequest,
    ChatResponse,
    HealthResponse,
    IdentityCardResponse,
    StatusResponse,
)
from nova.model.exceptions import ModelProviderError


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
