import pytest

from fastapi.testclient import TestClient
from app.main import create_app


@pytest.fixture
def client():
    """Create a fresh application client for each test."""
    with TestClient(create_app()) as test_client:
        yield test_client


def test_health_status_code(client):
    """Verify that the endpoint responds successfully."""
    response = client.get("/api/health")

    assert response.status_code == 200


def test_health_response_body(client):
    """Verify the exact health response."""
    response = client.get("/api/health")

    assert response.json() == {"status": "ok"}


def test_health_content_type(client):
    """Verify that the endpoint returns JSON."""
    response = client.get("/api/health")

    assert response.headers["content-type"].startswith(
        "application/json"
    )


def test_health_rejects_post(client):
    """Verify that unsupported HTTP methods are rejected."""
    response = client.post("/api/health")

    assert response.status_code == 405