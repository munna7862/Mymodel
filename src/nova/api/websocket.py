"""WebSocket handler for bidirectional streaming and client cancellation."""

import asyncio
import json
import logging
import time
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from nova.agent.orchestrator import NovaAgent
from nova.agent.schemas import ChatMessage
from nova.api.recall import local_chat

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
        use_memory: bool,
        request_id: str | None,
    ) -> None:
        """Background generator task streaming tokens over websocket."""
        correlation = {"request_id": request_id} if request_id else {}
        try:
            start_t = time.perf_counter()
            token_count = 0

            research = await agent.research_context(
                message, history, enabled=use_memory and local_chat(websocket),
            )
            async for token_delta in agent.stream(
                research=research,
                message=message,
                history=history,
                temperature=temperature,
                max_tokens=max_tokens,
            ):
                token_count += 1
                await websocket.send_json({
                    "type": "token",
                    **correlation,
                    "delta": token_delta,
                })

            elapsed_ms = (time.perf_counter() - start_t) * 1000.0
            await websocket.send_json({
                "type": "done",
                **correlation,
                "metadata": {
                    "total_tokens": token_count,
                    "elapsed_ms": round(elapsed_ms, 2),
                    "model": agent.provider.model_name,
                    "recall": research.model_dump(mode="json"),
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
                    **correlation,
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

                request_id = data.get("request_id")
                if request_id is not None and (not isinstance(request_id, str) or len(request_id) > 64):
                    await websocket.send_json({"type": "error", "code": "INVALID_MESSAGE",
                                               "message": "Invalid request identifier."})
                    continue
                use_memory = data.get("use_memory", True)
                if not isinstance(use_memory, bool) or len(message) > 32768:
                    await websocket.send_json({
                        "type": "error", "code": "INVALID_MESSAGE",
                        "message": "Use a boolean use_memory option and a message of at most 32768 characters.",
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
                        use_memory=use_memory,
                        request_id=request_id,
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


class LiveBroadcastHub:
    """Centralized manager for real-time WebSocket cognitive and mission event broadcasts."""

    def __init__(self, max_history: int = 100) -> None:
        self._clients: Dict[WebSocket, Optional[set[str]]] = {}
        self._history: List[Dict[str, Any]] = []
        self._max_history = max_history
        self._lock = asyncio.Lock()

    async def register(self, websocket: WebSocket, categories: Optional[List[str]] = None) -> None:
        async with self._lock:
            filter_set = set(c.lower() for c in categories) if categories else None
            self._clients[websocket] = filter_set

    async def unregister(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._clients.pop(websocket, None)

    async def update_filter(self, websocket: WebSocket, categories: Optional[List[str]]) -> None:
        async with self._lock:
            if websocket in self._clients:
                self._clients[websocket] = set(c.lower() for c in categories) if categories else None

    async def broadcast(self, event: Dict[str, Any]) -> int:
        """Broadcast event to all connected clients respecting category filters."""
        if "timestamp" not in event:
            event["timestamp"] = time.time()
        category = str(event.get("category", "thought")).lower()

        async with self._lock:
            self._history.append(event)
            if len(self._history) > self._max_history:
                self._history.pop(0)

            disconnected: List[WebSocket] = []
            sent_count = 0
            for ws, filter_set in list(self._clients.items()):
                if filter_set is not None and category not in filter_set:
                    continue
                try:
                    await ws.send_json({
                        "type": "live_event",
                        "event": event,
                    })
                    sent_count += 1
                except Exception:
                    disconnected.append(ws)

            for ws in disconnected:
                self._clients.pop(ws, None)

            return sent_count

    def get_history(self, limit: int = 50) -> List[Dict[str, Any]]:
        return list(self._history[-limit:])


# Hub for the default ASGI application and standalone publishers.
live_hub = LiveBroadcastHub()


async def broadcast_live_event(
    category: str,
    title: str,
    content: str,
    metadata: Optional[Dict[str, Any]] = None,
    *,
    hub: LiveBroadcastHub = live_hub,
) -> int:
    """Convenience helper to broadcast a live cognitive or system event."""
    event = {
        "id": f"evt-{int(time.time()*1000)}",
        "category": category,
        "title": title,
        "content": content,
        "metadata": metadata or {},
        "timestamp": time.time(),
    }
    return await hub.broadcast(event)


@ws_router.websocket("/live")
async def websocket_live_endpoint(websocket: WebSocket) -> None:
    """Stream live thought loops, metacognitive critiques, dreams, verifications, and mission events."""
    await websocket.accept()

    agent: Optional[NovaAgent] = getattr(websocket.app.state, "agent", None)
    agent_name = agent.identity.config.name if agent else "Nova"
    agent_ver = agent.identity.config.version if agent else "2.0"

    hub: LiveBroadcastHub = websocket.app.state.live_hub
    await hub.register(websocket)

    # Initial handshake frame
    await websocket.send_json({
        "type": "connected",
        "message": f"Connected to Nova Live Cognitive Stream ({agent_name} v{agent_ver}).",
        "history": hub.get_history(limit=20),
        "timestamp": time.time(),
    })

    try:
        while True:
            try:
                # Wait for client frame with heartbeat timeout
                raw_text = await asyncio.wait_for(websocket.receive_text(), timeout=15.0)
                try:
                    data = json.loads(raw_text)
                except json.JSONDecodeError:
                    await websocket.send_json({
                        "type": "error",
                        "code": "INVALID_JSON",
                        "message": "Payload must be valid JSON.",
                    })
                    continue

                if not isinstance(data, dict):
                    await websocket.send_json({
                        "type": "error",
                        "code": "INVALID_FRAME",
                        "message": "Root payload must be a JSON object.",
                    })
                    continue

                action = data.get("action")

                if action == "ping":
                    await websocket.send_json({
                        "type": "pong",
                        "timestamp": time.time(),
                    })

                elif action == "subscribe":
                    cats = data.get("categories")
                    if cats is not None and not isinstance(cats, list):
                        await websocket.send_json({
                            "type": "error",
                            "code": "INVALID_CATEGORIES",
                            "message": "'categories' must be a list of strings or null.",
                        })
                        continue
                    await hub.update_filter(websocket, cats)
                    await websocket.send_json({
                        "type": "subscribed",
                        "categories": cats,
                    })

                elif action == "get_history":
                    limit = int(data.get("limit", 50))
                    await websocket.send_json({
                        "type": "history",
                        "events": hub.get_history(limit=limit),
                    })

                elif action == "emit":
                    # Allow client or test harnesses to push an event
                    evt = data.get("event", {})
                    if isinstance(evt, dict) and "category" in evt and "content" in evt:
                        await hub.broadcast(evt)
                        await websocket.send_json({"type": "emitted", "status": "ok"})
                    else:
                        await websocket.send_json({
                            "type": "error",
                            "code": "INVALID_EVENT",
                            "message": "Event must contain 'category' and 'content'.",
                        })

                else:
                    await websocket.send_json({
                        "type": "error",
                        "code": "UNKNOWN_ACTION",
                        "message": f"Action '{action}' is not supported on /ws/live.",
                    })

            except asyncio.TimeoutError:
                # Send periodic heartbeat ping
                await websocket.send_json({
                    "type": "heartbeat",
                    "timestamp": time.time(),
                })

    except WebSocketDisconnect:
        logger.info("WebSocket live stream client disconnected.")
    except Exception as err:
        logger.error("Live stream WebSocket error: %s", err, exc_info=True)
    finally:
        await hub.unregister(websocket)


