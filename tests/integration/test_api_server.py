"""Integration tests for FastAPI REST endpoints using httpx AsyncClient."""

import json
import pytest
from httpx import ASGITransport, AsyncClient

from nova.agent.orchestrator import NovaAgent
from nova.api.app import create_app
from nova.identity.manager import IdentityManager
from nova.model.exceptions import ModelProviderError
from nova.model.mock import MockProvider


@pytest.fixture
def test_app():
    """Create test application with MockProvider."""
    provider = MockProvider(
        model_name="mock-dolphin-3b",
        default_response="This is a test response from Nova API.",
        response_mapping={
            "hello": "Greetings! I am Nova, your cognitive assistant.",
            "stream": "Stream token one two three four done.",
        },
    )
    identity = IdentityManager("config/identity.yaml")
    agent = NovaAgent(provider=provider, identity_manager=identity)
    return create_app(agent=agent)


@pytest.mark.asyncio
async def test_health_endpoint_healthy(test_app):
    """TC-S02-HP-06: GET /api/v1/health returns HTTP 200 with healthy provider status."""
    async with AsyncClient(
        transport=ASGITransport(app=test_app), base_url="http://test"
    ) as client:
        response = await client.get("/api/v1/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["provider_health"]["healthy"] is True
    assert data["provider_health"]["provider_name"] == "MockProvider"
    assert data["uptime_seconds"] >= 0.0


@pytest.mark.asyncio
async def test_status_endpoint(test_app):
    """TC-S02-HP-07: GET /api/v1/status returns agent runtime status."""
    async with AsyncClient(
        transport=ASGITransport(app=test_app), base_url="http://test"
    ) as client:
        response = await client.get("/api/v1/status")

    assert response.status_code == 200
    data = response.json()
    assert data["agent_name"] == "Nova"
    assert data["agent_version"] == "1.0.0"
    assert data["active_model"] == "mock-dolphin-3b"
    assert data["is_ready"] is True


@pytest.mark.asyncio
async def test_identity_endpoint(test_app):
    """TC-S02-HP-08: GET /api/v1/identity returns public identity metadata."""
    async with AsyncClient(
        transport=ASGITransport(app=test_app), base_url="http://test"
    ) as client:
        response = await client.get("/api/v1/identity")

    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "Nova"
    assert data["version"] == "1.0.0"
    assert len(data["traits"]) >= 2
    assert data["principles_count"] >= 3
    assert data["communication_style"] != ""


@pytest.mark.asyncio
async def test_chat_synchronous_success(test_app):
    """TC-S02-HP-09: POST /api/v1/chat (stream=False) returns structured ChatResponse."""
    payload = {
        "message": "hello",
        "stream": False,
        "temperature": 0.7,
    }
    async with AsyncClient(
        transport=ASGITransport(app=test_app), base_url="http://test"
    ) as client:
        response = await client.post("/api/v1/chat", json=payload)

    assert response.status_code == 200
    data = response.json()
    assert data["response"] == "Greetings! I am Nova, your cognitive assistant."
    assert data["model"] == "mock-dolphin-3b"
    assert "usage" in data
    assert "timing" in data
    assert data["finish_reason"] == "stop"


@pytest.mark.asyncio
async def test_chat_streaming_sse_success(test_app):
    """TC-S02-HP-10: POST /api/v1/chat (stream=True) emits Server-Sent Events (SSE)."""
    payload = {
        "message": "stream",
        "stream": True,
    }
    async with AsyncClient(
        transport=ASGITransport(app=test_app), base_url="http://test"
    ) as client:
        response = await client.post("/api/v1/chat", json=payload)

    assert response.status_code == 200
    assert "text/event-stream" in response.headers["content-type"]

    body = response.text
    assert "data: " in body
    assert "[DONE]" in body

    # Parse individual SSE lines
    lines = [line for line in body.split("\n") if line.startswith("data: ")]
    assert len(lines) >= 3

    # Check first chunk
    first_json = json.loads(lines[0].replace("data: ", ""))
    assert "delta" in first_json
    assert first_json["done"] is False


@pytest.mark.asyncio
async def test_chat_validation_error_empty_message(test_app):
    """TC-S02-NP-03: Empty message payload returns HTTP 422 with APIErrorResponse."""
    payload = {
        "message": "   ",  # Whitespace only
        "stream": False,
    }
    async with AsyncClient(
        transport=ASGITransport(app=test_app), base_url="http://test"
    ) as client:
        response = await client.post("/api/v1/chat", json=payload)

    assert response.status_code == 422
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "VALIDATION_ERROR"
    assert data["status_code"] == 422


@pytest.mark.asyncio
async def test_chat_provider_failure_returns_503(test_app):
    """TC-S02-NP-04: Provider exception yields HTTP 503 with standardized error format."""
    failing_provider = MockProvider(
        error_to_raise=ModelProviderError("Synthetic backend error")
    )
    failing_agent = NovaAgent(
        provider=failing_provider, identity_manager=IdentityManager("config/identity.yaml")
    )
    failing_app = create_app(agent=failing_agent)

    payload = {
        "message": "Trigger failure",
        "stream": False,
    }
    async with AsyncClient(
        transport=ASGITransport(app=failing_app), base_url="http://test"
    ) as client:
        response = await client.post("/api/v1/chat", json=payload)

    assert response.status_code == 503
    data = response.json()
    assert data["success"] is False
    assert data["status_code"] == 503


@pytest.mark.asyncio
async def test_security_headers_present(test_app):
    """Verify presence of OWASP security headers on HTTP responses."""
    async with AsyncClient(
        transport=ASGITransport(app=test_app), base_url="http://test"
    ) as client:
        response = await client.get("/api/v1/status")

    headers = response.headers
    assert headers.get("X-Content-Type-Options") == "nosniff"
    assert headers.get("X-Frame-Options") == "DENY"
    assert headers.get("X-XSS-Protection") == "1; mode=block"
    assert "Strict-Transport-Security" in headers


@pytest.mark.asyncio
async def test_unknown_route_returns_404(test_app):
    """TC-S02-NP-07: Unknown endpoint returns 404 standard envelope."""
    async with AsyncClient(
        transport=ASGITransport(app=test_app), base_url="http://test"
    ) as client:
        response = await client.get("/api/v1/unknown-nonexistent-route")

    assert response.status_code == 404
    data = response.json()
    assert data["success"] is False
    assert data["status_code"] == 404
