"""WebSocket handler for bidirectional streaming and client cancellation."""

import asyncio
import json
import logging
import time
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from nova.agent.orchestrator import NovaAgent
from nova.agent.schemas import ChatMessage

logger = logging.getLogger(__name__)

ws_router = APIRouter(prefix="/api/v1/ws", tags=["Nova WebSocket"])


@ws_router.websocket("/chat")
async def websocket_chat_endpoint(websocket: WebSocket) -> None:
    """Bi-directional WebSocket chat interface with real-time token streaming and cancellation."""
    await websocket.accept()

    agent: Optional[NovaAgent] = getattr(websocket.app.state, "agent", None)
    if agent is None:
        await websocket.send_json({
            "type": "error",
            "code": "AGENT_NOT_READY",
            "message": "NovaAgent is not initialized on server.",
        })
        await websocket.close(code=1011)
        return

    # Send initial connection confirmation
    await websocket.send_json({
        "type": "connected",
        "message": f"Connected to NovaAgent ({agent.identity.config.name} v{agent.identity.config.version}).",
    })

    current_streaming_task: Optional[asyncio.Task] = None

    async def run_streaming_job(
        message: str,
        history: Optional[List[ChatMessage]],
        temperature: Optional[float],
        max_tokens: Optional[int],
    ) -> None:
        """Background generator task streaming tokens over websocket."""
        try:
            start_t = time.perf_counter()
            token_count = 0

            async for token_delta in agent.stream(
                message=message,
                history=history,
                temperature=temperature,
                max_tokens=max_tokens,
            ):
                token_count += 1
                await websocket.send_json({
                    "type": "token",
                    "delta": token_delta,
                })

            elapsed_ms = (time.perf_counter() - start_t) * 1000.0
            await websocket.send_json({
                "type": "done",
                "metadata": {
                    "total_tokens": token_count,
                    "elapsed_ms": round(elapsed_ms, 2),
                    "model": agent.provider.model_name,
                },
            })
        except asyncio.CancelledError:
            # Client cancelled/aborted stream
            logger.info("WebSocket streaming task cancelled by client.")
        except Exception as err:
            logger.error("Error during WebSocket streaming: %s", err, exc_info=True)
            try:
                await websocket.send_json({
                    "type": "error",
                    "code": "GENERATION_FAILED",
                    "message": str(err),
                })
            except Exception:
                pass

    try:
        while True:
            raw_text = await websocket.receive_text()

            try:
                data = json.loads(raw_text)
            except json.JSONDecodeError:
                await websocket.send_json({
                    "type": "error",
                    "code": "INVALID_JSON",
                    "message": "Payload must be a valid JSON object.",
                })
                continue

            if not isinstance(data, dict):
                await websocket.send_json({
                    "type": "error",
                    "code": "INVALID_FRAME",
                    "message": "Payload root must be a JSON mapping.",
                })
                continue

            action = data.get("action")

            if action == "ping":
                await websocket.send_json({
                    "type": "pong",
                    "timestamp": time.time(),
                })
                continue

            elif action == "abort":
                if current_streaming_task is not None and not current_streaming_task.done():
                    current_streaming_task.cancel()
                    current_streaming_task = None
                    await websocket.send_json({
                        "type": "aborted",
                        "message": "Active generation aborted.",
                    })
                else:
                    await websocket.send_json({
                        "type": "aborted",
                        "message": "No active generation to abort.",
                    })
                continue

            elif action == "chat":
                # Abort any prior running task if still running
                if current_streaming_task is not None and not current_streaming_task.done():
                    current_streaming_task.cancel()

                message = data.get("message")
                if not message or not isinstance(message, str) or not message.strip():
                    await websocket.send_json({
                        "type": "error",
                        "code": "INVALID_MESSAGE",
                        "message": "The 'message' field is required and cannot be empty.",
                    })
                    continue

                raw_history = data.get("history")
                parsed_history: Optional[List[ChatMessage]] = None
                if raw_history and isinstance(raw_history, list):
                    try:
                        parsed_history = [ChatMessage(**item) for item in raw_history]
                    except Exception as err:
                        await websocket.send_json({
                            "type": "error",
                            "code": "INVALID_HISTORY",
                            "message": f"Malformed history item: {err}",
                        })
                        continue

                temperature = data.get("temperature")
                max_tokens = data.get("max_tokens")

                # Spawn streaming task
                current_streaming_task = asyncio.create_task(
                    run_streaming_job(
                        message=message,
                        history=parsed_history,
                        temperature=temperature,
                        max_tokens=max_tokens,
                    )
                )

            else:
                await websocket.send_json({
                    "type": "error",
                    "code": "UNKNOWN_ACTION",
                    "message": f"Action '{action}' is not recognized. Supported: 'chat', 'ping', 'abort'.",
                })

    except WebSocketDisconnect:
        logger.info("WebSocket client disconnected cleanly.")
        if current_streaming_task is not None and not current_streaming_task.done():
            current_streaming_task.cancel()
    except Exception as err:
        logger.error("Unhandled WebSocket exception: %s", err, exc_info=True)
        if current_streaming_task is not None and not current_streaming_task.done():
            current_streaming_task.cancel()


@ws_router.websocket("/telemetry")
async def websocket_telemetry_endpoint(websocket: WebSocket) -> None:
    """Stream live telemetry events from EventBus to connected dashboard client."""
    await websocket.accept()

    event_queue: asyncio.Queue[Dict[str, Any]] = asyncio.Queue(maxsize=100)

    async def telemetry_listener(event: Any) -> None:
        try:
            event_dict = event.to_dict() if hasattr(event, "to_dict") else dict(event)
            if not event_queue.full():
                await event_queue.put(event_dict)
        except Exception:
            pass

    # Attach listener to app state event bus if available
    event_bus = getattr(websocket.app.state, "event_bus", None)
    if event_bus is not None:
        event_bus.subscribe(telemetry_listener)

    await websocket.send_json({
        "type": "telemetry_connected",
        "timestamp": time.time(),
    })

    try:
        while True:
            # Check for queued events or ping from client
            try:
                event_data = await asyncio.wait_for(event_queue.get(), timeout=1.0)
                await websocket.send_json({
                    "type": "event",
                    "data": event_data,
                })
            except asyncio.TimeoutError:
                # Heartbeat
                await websocket.send_json({"type": "heartbeat", "timestamp": time.time()})
    except WebSocketDisconnect:
        logger.info("WebSocket telemetry client disconnected cleanly.")
    except Exception as err:
        logger.error("Telemetry WebSocket error: %s", err, exc_info=True)
    finally:
        if event_bus is not None:
            event_bus.unsubscribe(telemetry_listener)

