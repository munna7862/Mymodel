"""Unit tests for Web GUI static asset serving and SPA routing."""

import pytest
from starlette.testclient import TestClient

from nova.api.app import create_app
from nova.model.mock import MockProvider


@pytest.fixture
def client() -> TestClient:
    """Provide a TestClient instance bound to a fresh FastAPI test app."""
    app = create_app(provider=MockProvider(model_name="mock-dolphin-3b"))
    return TestClient(app)


def test_dashboard_entrypoint_html(client: TestClient) -> None:
    """TC-27.1.01: Verify GET /dashboard returns index.html."""
    resp = client.get("/dashboard")
    assert resp.status_code == 200
    assert "text/html" in resp.headers.get("content-type", "")
    assert "NOVA COGNITIVE COMMAND" in resp.text
    assert "id=\"graph-canvas\"" in resp.text


def test_root_entrypoint_html(client: TestClient) -> None:
    """TC-27.1.01: Verify GET / returns index.html."""
    resp = client.get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers.get("content-type", "")
    assert "Project NOVA" in resp.text


def test_static_css_stylesheet(client: TestClient) -> None:
    """TC-27.1.02: Verify GET /static/css/dashboard.css returns valid CSS."""
    resp = client.get("/static/css/dashboard.css")
    assert resp.status_code == 200
    assert "text/css" in resp.headers.get("content-type", "")
    assert "--bg-base:" in resp.text
    assert ".glass-panel" in resp.text


def test_static_js_modules(client: TestClient) -> None:
    """TC-27.1.03: Verify GET /static/js/app.js and modules return javascript."""
    modules = [
        "/static/js/app.js",
        "/static/js/websocket_client.js",
        "/static/js/cognitive_stream.js",
        "/static/js/knowledge_graph.js",
        "/static/js/telemetry.js",
        "/static/js/mission_control.js",
        "/static/js/chat_console.js",
    ]
    for mod in modules:
        resp = client.get(mod)
        assert resp.status_code == 200
        assert any(t in resp.headers.get("content-type", "") for t in ["javascript", "text/plain"])


def test_spa_deep_link_fallback(client: TestClient) -> None:
    """TC-27.1.04: Verify deep-linking like /dashboard/graph serves index.html."""
    resp = client.get("/dashboard/graph")
    assert resp.status_code == 200
    assert "text/html" in resp.headers.get("content-type", "")
    assert "NOVA COGNITIVE COMMAND" in resp.text


def test_nonexistent_static_file_returns_404(client: TestClient) -> None:
    """TC-27.1.05: Verify GET /static/non_existent.png returns 404."""
    resp = client.get("/static/non_existent.png")
    assert resp.status_code == 404
