"""Unit tests for Web GUI Dashboard REST API endpoints."""

import json
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest
from nova.memory.models import RelationEdgeCreate
from nova.scheduler.resource_manager import HardwareSnapshot
from starlette.testclient import TestClient

from nova.api.app import create_app
from nova.model.mock import MockProvider


@pytest.fixture
def client(tmp_path: Path, monkeypatch) -> Iterator[TestClient]:
    """Provide a TestClient instance bound to a fresh FastAPI test app."""
    app = create_app(provider=MockProvider(model_name="mock-dolphin-3b"))
    monkeypatch.chdir(tmp_path)
    with TestClient(app) as test_client:
        assert test_client.get("/api/v1/graph").json()["nodes"] == []
        test_client.portal.call(
            app.state.graph_store.add_relation,
            RelationEdgeCreate(subject="ReAct", predicate="uses", object="Planner"),
        )
        yield test_client


def test_get_knowledge_graph(client: TestClient) -> None:
    """TC-27.3.01: Verify GET /api/v1/graph returns nodes and edges."""
    resp = client.get("/api/v1/graph")
    assert resp.status_code == 200
    data = resp.json()
    assert "nodes" in data
    assert "edges" in data
    assert data["total_nodes"] >= 1
    assert data["total_edges"] >= 1
    # Check node structure
    first_node = data["nodes"][0]
    assert "id" in first_node
    assert "label" in first_node
    assert "entity_type" in first_node
    assert "confidence" in first_node


def test_search_knowledge_graph(client: TestClient) -> None:
    """TC-27.3.02: Verify GET /api/v1/graph/search filters by query."""
    resp = client.get("/api/v1/graph/search?query=react")
    assert resp.status_code == 200
    data = resp.json()
    assert data["query"] == "react"
    assert data["match_count"] >= 1
    assert any("react" in n["id"].lower() or "react" in n["label"].lower() for n in data["nodes"])


def test_get_knowledge_graph_node_success(client: TestClient) -> None:
    """TC-27.3.03: Verify GET /api/v1/graph/node/{id} returns node details."""
    entity = client.get("/api/v1/graph/search?query=react").json()["nodes"][0]
    resp = client.get("/api/v1/graph/node/" + entity["id"])
    assert resp.status_code == 200
    node = resp.json()
    assert node == entity
    assert node["label"] == "ReAct"


def test_get_knowledge_graph_node_not_found(client: TestClient) -> None:
    """TC-27.3.04: Verify GET /api/v1/graph/node/{invalid_id} returns 404."""
    resp = client.get("/api/v1/graph/node/non_existent_node_999")
    assert resp.status_code == 404
    err = resp.json()
    assert err["success"] is False
    assert "HTTP_404" in err["error"]["code"]


def test_get_hardware_telemetry(client: TestClient) -> None:
    """TC-27.4.01: Verify GET /api/v1/telemetry/hardware returns telemetry counters."""
    resp = client.get("/api/v1/telemetry/hardware")
    assert resp.status_code == 200
    data = resp.json()
    assert "gpu_available" in data
    assert "device_name" in data
    assert "vram_allocated_mb" in data
    assert "vram_total_mb" in data
    assert "ram_used_gb" in data
    assert "cpu_utilization_pct" in data
    assert data["timestamp"] > 0


def test_get_training_metrics(client: TestClient) -> None:
    """TC-27.4.02: Verify GET /api/v1/training/metrics returns loss curve points."""
    idle = client.get("/api/v1/training/metrics").json()
    assert idle["status"] == "idle"
    assert idle["metrics"] == []
    run = Path("models/candidates/example/training_run_manifest.json")
    run.parent.mkdir(parents=True)
    run.write_text(json.dumps({
        "run_id": "example", "base_model_name_or_path": "test-model", "status": "COMPLETED",
        "loss_history": [{"step": 7, "loss": 1.25, "learning_rate": 0.001}],
    }))
    resp = client.get("/api/v1/training/metrics")
    assert resp.status_code == 200
    data = resp.json()
    assert data["run_id"] == "example"
    assert data["simulated"] is True
    assert data["current_step"] == 7
    assert "model_name" in data
    assert "metrics" in data
    assert len(data["metrics"]) > 0
    first_pt = data["metrics"][0]
    assert "step" in first_pt
    assert "loss" in first_pt
    assert "learning_rate" in first_pt


def test_mission_lifecycle_flow(client: TestClient) -> None:
    """TC-27.4.03 - TC-27.4.05: Verify mission launch, list, detail, and stop."""
    # Keep the provider call pending until the stop request arrives.
    client.app.state.agent.provider.simulated_latency_s = 30
    # 1. Launch Mission
    launch_resp = client.post(
        "/api/v1/missions",
        json={"goal": "Synthesize empirical benchmark results for scaling laws", "max_steps": 4},
    )
    assert launch_resp.status_code == 202
    launch_data = launch_resp.json()
    mission_id = launch_data["mission_id"]
    assert mission_id.startswith("mis-")
    assert launch_data["status"] == "RUNNING"

    # 2. List Missions
    list_resp = client.get("/api/v1/missions")
    assert list_resp.status_code == 200
    missions = list_resp.json()
    assert any(m["mission_id"] == mission_id for m in missions)

    # 3. Get Mission Detail
    detail_resp = client.get(f"/api/v1/missions/{mission_id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["mission_id"] == mission_id
    assert len(detail["steps"]) >= 1

    # 4. Stop Mission
    stop_resp = client.post(f"/api/v1/missions/{mission_id}/stop")
    assert stop_resp.status_code == 200
    stop_data = stop_resp.json()
    assert stop_data["status"] == "STOPPED"

    # 5. Check Stopped State in detail
    recheck_resp = client.get(f"/api/v1/missions/{mission_id}")
    assert recheck_resp.json()["status"] == "STOPPED"


def test_mission_validation_error_empty_goal(client: TestClient) -> None:
    """TC-27.4.06: Verify empty mission goal returns 422 validation error."""
    resp = client.post("/api/v1/missions", json={"goal": "   "})
    assert resp.status_code == 422
    err = resp.json()
    assert err["success"] is False
    assert err["error"]["code"] == "VALIDATION_ERROR"


def test_mission_not_found_error(client: TestClient) -> None:
    """TC-27.4.07: Verify non-existent mission returns 404."""
    resp = client.get("/api/v1/missions/invalid_mis_999")
    assert resp.status_code == 404
    assert resp.json()["success"] is False

def test_unavailable_sensor(client: TestClient):
    reading = HardwareSnapshot(gpu_available=True, gpu_vram_total_gb=6, gpu_vram_free_gb=4)
    with patch("nova.api.routes.HardwareTelemetryCollector.collect", return_value=reading):
        data = client.get("/api/v1/telemetry/hardware").json()
    assert data["gpu_temperature_c"] is None
    assert data["vram_allocated_mb"] == 2048


def test_dpo_history_and_partial_file(client: TestClient):
    run = Path("models/dpo_adapter/test/training_metrics.json")
    run.parent.mkdir(parents=True)
    run.write_text("[")
    assert client.get("/api/v1/training/metrics").json()["status"] == "unavailable"
    run.with_name("adapter_config.json").write_text('{"candidate_id":"test","base_model":"base"}')
    run.write_text('[{"step":4,"epoch":1,"loss":0.5}]')
    data = client.get("/api/v1/training/metrics").json()
    assert data["simulated"]
    assert data["metrics"][0]["learning_rate"] is None
