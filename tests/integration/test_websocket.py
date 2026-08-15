"""Integration tests for WebSocket chat endpoint using Starlette TestClient."""

import pytest
from starlette.testclient import TestClient

from nova.agent.orchestrator import NovaAgent
from nova.api.app import create_app
from nova.identity.manager import IdentityManager
from nova.model.mock import MockProvider


@pytest.fixture
def ws_test_client() -> TestClient:
    """Create TestClient with configured NovaAgent."""
    provider = MockProvider(
        model_name="mock-dolphin-3b",
        default_response="Alpha Beta Gamma Delta.",
        response_mapping={
            "hello": "Hello from Nova WebSocket.",
        },
    )
    identity = IdentityManager("config/identity.yaml")
    agent = NovaAgent(provider=provider, identity_manager=identity)
    app = create_app(agent=agent)
    return TestClient(app)


def test_websocket_connection_and_ping(ws_test_client: TestClient):
    """TC-S02-HP-12: WebSocket connection establishes and responds to ping."""
    with ws_test_client.websocket_connect("/api/v1/ws/chat") as ws:
        # Initial greeting frame
        connect_msg = ws.receive_json()
        assert connect_msg["type"] == "connected"
        assert "Connected to NovaAgent" in connect_msg["message"]

        # Send ping
        ws.send_json({"action": "ping"})
        pong_msg = ws.receive_json()
        assert pong_msg["type"] == "pong"
        assert "timestamp" in pong_msg


def test_websocket_chat_streaming(ws_test_client: TestClient):
    """TC-S02-HP-11: WebSocket streams token deltas and ends with done frame."""
    with ws_test_client.websocket_connect("/api/v1/ws/chat") as ws:
        # Initial greeting
        ws.receive_json()

        # Send chat action
        ws.send_json({"action": "chat", "message": "hello"})

        received_tokens = []
        done_frame = None

        while True:
            frame = ws.receive_json()
            if frame["type"] == "token":
                received_tokens.append(frame["delta"])
            elif frame["type"] == "done":
                done_frame = frame
                break

        full_text = "".join(received_tokens)
        assert full_text == "Hello from Nova WebSocket."
        assert done_frame is not None
        assert done_frame["metadata"]["total_tokens"] > 0
        assert done_frame["metadata"]["model"] == "mock-dolphin-3b"


def test_websocket_abort_action(ws_test_client: TestClient):
    """TC-S02-BC-04: Client sending abort action receives aborted frame."""
    with ws_test_client.websocket_connect("/api/v1/ws/chat") as ws:
        ws.receive_json()  # connection greeting

        ws.send_json({"action": "abort"})
        abort_frame = ws.receive_json()
        assert abort_frame["type"] == "aborted"


def test_websocket_empty_message_error(ws_test_client: TestClient):
    """TC-S02-NP-05: Empty message in chat action returns error frame."""
    with ws_test_client.websocket_connect("/api/v1/ws/chat") as ws:
        ws.receive_json()  # connection greeting

        ws.send_json({"action": "chat", "message": "   "})
        error_frame = ws.receive_json()
        assert error_frame["type"] == "error"
        assert error_frame["code"] == "INVALID_MESSAGE"


def test_websocket_unknown_action_error(ws_test_client: TestClient):
    """Unknown action returns error frame without disconnecting."""
    with ws_test_client.websocket_connect("/api/v1/ws/chat") as ws:
        ws.receive_json()  # connection greeting

        ws.send_json({"action": "unsupported_action"})
        error_frame = ws.receive_json()
        assert error_frame["type"] == "error"
        assert error_frame["code"] == "UNKNOWN_ACTION"
