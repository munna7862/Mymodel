"""Integration test verifying end-to-end Dashboard REST and WebSocket flows."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from nova.api.app import create_app
from nova.model.mock import MockProvider


@pytest.fixture
def client(tmp_path, monkeypatch) -> Iterator[TestClient]:
    """Provide TestClient for full integration verification."""
    app = create_app(provider=MockProvider(model_name="mock-dolphin-3b"))
    monkeypatch.chdir(tmp_path)
    with TestClient(app) as test_client:
        yield test_client


def test_dashboard_full_integration_flow(client: TestClient) -> None:
    """Verify complete lifecycle: static load -> graph fetch -> telemetry -> mission launch -> live stream event."""
    # 1. Load HTML Entry Point
    index_resp = client.get("/dashboard")
    assert index_resp.status_code == 200
    assert "NOVA COGNITIVE COMMAND" in index_resp.text

    # 2. Fetch Knowledge Graph
    graph_resp = client.get("/api/v1/graph")
    assert graph_resp.status_code == 200
    graph_data = graph_resp.json()
    assert graph_data["nodes"] == []  # No seeded architecture diagram

    # 3. Fetch Hardware Telemetry
    telemetry_resp = client.get("/api/v1/telemetry/hardware")
    assert telemetry_resp.status_code == 200
    assert telemetry_resp.json()["ram_total_gb"] > 0

    # 4. Open Live WebSocket Stream
    with client.websocket_connect("/ws/live") as ws:
        handshake = ws.receive_json()
        assert handshake["type"] == "connected"

        # 5. Launch Mission via REST
        mission_resp = client.post(
            "/api/v1/missions",
            json={"goal": "End-to-end dashboard integration mission test", "max_steps": 2},
        )
        assert mission_resp.status_code == 202
        mission_id = mission_resp.json()["mission_id"]

        # Confirm that HTTP and WebSocket traffic share the same app state.
        for _ in range(8):
            frame = ws.receive_json()
            assert frame["type"] == "live_event"
            event = frame["event"]
            assert event["metadata"]["mission_id"] == mission_id
            if event["title"] == "Mission COMPLETED":
                break
        else:
            pytest.fail("No completion event for the launched mission")

        detail_resp = client.get(f"/api/v1/missions/{mission_id}")
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        assert detail["status"] == "COMPLETED"
        assert len(detail["steps"]) == 2
        assert "mock provider" in detail["summary"]
        report = Path(detail["artifacts"][0])
        assert "mock provider" in report.read_text(encoding="utf-8")
        assert detail_resp.json()["mission_id"] == mission_id
