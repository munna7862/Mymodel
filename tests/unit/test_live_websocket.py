"""Unit tests for WebSocket /ws/live real-time cognitive streaming."""

import asyncio
import pytest
from starlette.testclient import TestClient

from nova.api.app import create_app
from nova.api.websocket import broadcast_live_event, live_hub
from nova.model.mock import MockProvider


@pytest.fixture
def client() -> TestClient:
    """Provide a TestClient instance bound to a fresh FastAPI test app."""
    app = create_app(provider=MockProvider(model_name="mock-dolphin-3b"))
    return TestClient(app)


def test_live_websocket_connection_and_handshake(client: TestClient) -> None:
    """TC-27.2.01: Verify WebSocket /ws/live accepts connection and sends initial handshake."""
    with client.websocket_connect("/ws/live") as ws:
        frame = ws.receive_json()
        assert frame["type"] == "connected"
        assert "history" in frame
        assert "Nova Live Cognitive Stream" in frame["message"]


def test_live_websocket_ping_pong(client: TestClient) -> None:
    """TC-27.2.02: Verify ping action returns pong with timestamp."""
    with client.websocket_connect("/ws/live") as ws:
        # Handshake
        _ = ws.receive_json()

        # Send ping
        ws.send_json({"action": "ping"})
        pong = ws.receive_json()
        assert pong["type"] == "pong"
        assert "timestamp" in pong


def test_live_websocket_subscribe_categories(client: TestClient) -> None:
    """TC-27.2.04: Verify subscription filtering on /ws/live."""
    with client.websocket_connect("/ws/live") as ws:
        _ = ws.receive_json()

        # Subscribe to thoughts only
        ws.send_json({"action": "subscribe", "categories": ["thought"]})
        sub_resp = ws.receive_json()
        assert sub_resp["type"] == "subscribed"
        assert sub_resp["categories"] == ["thought"]


def test_live_websocket_get_history(client: TestClient) -> None:
    """TC-27.2.01: Verify get_history action returns buffered event list."""
    with client.websocket_connect("/ws/live") as ws:
        _ = ws.receive_json()

        ws.send_json({"action": "get_history", "limit": 10})
        hist_resp = ws.receive_json()
        assert hist_resp["type"] == "history"
        assert isinstance(hist_resp["events"], list)


def test_live_websocket_emit_event(client: TestClient) -> None:
    """TC-27.2.03: Verify client emit action broadcasts live event."""
    with client.websocket_connect("/ws/live") as ws:
        _ = ws.receive_json()

        evt = {
            "category": "thought",
            "title": "Epistemic Goal Deconstruction",
            "content": "Testing real-time thought propagation.",
        }
        ws.send_json({"action": "emit", "event": evt})

        # Broadcast frame arrives first or emit acknowledgement
        frame1 = ws.receive_json()
        frame2 = ws.receive_json()
        frames = [frame1, frame2]

        types = [f["type"] for f in frames]
        assert "live_event" in types
        assert "emitted" in types

        live_frame = next(f for f in frames if f["type"] == "live_event")
        assert live_frame["event"]["category"] == "thought"
        assert live_frame["event"]["title"] == "Epistemic Goal Deconstruction"



def test_live_websocket_malformed_json_error(client: TestClient) -> None:
    """TC-27.2.05: Verify malformed JSON returns structured error frame."""
    with client.websocket_connect("/ws/live") as ws:
        _ = ws.receive_json()

        ws.send_text("THIS_IS_NOT_VALID_JSON{")
        err_frame = ws.receive_json()
        assert err_frame["type"] == "error"
        assert err_frame["code"] == "INVALID_JSON"


def test_live_websocket_unknown_action_error(client: TestClient) -> None:
    """TC-27.2.06: Verify unknown action returns UNKNOWN_ACTION error."""
    with client.websocket_connect("/ws/live") as ws:
        _ = ws.receive_json()

        ws.send_json({"action": "invalid_unknown_action"})
        err_frame = ws.receive_json()
        assert err_frame["type"] == "error"
        assert err_frame["code"] == "UNKNOWN_ACTION"


@pytest.mark.asyncio
async def test_broadcast_live_event_helper() -> None:
    """TC-27.2.03: Verify broadcast_live_event helper updates history buffer."""
    sent = await broadcast_live_event(
        category="dream",
        title="Offline Dream Reflection",
        content="Testing broadcast_live_event helper.",
    )
    history = live_hub.get_history(limit=5)
    assert any(h.get("title") == "Offline Dream Reflection" for h in history)
