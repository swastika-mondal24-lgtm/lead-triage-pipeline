from fastapi.testclient import TestClient

from app.main import app
from app.routers import health as health_module

client = TestClient(app)


def test_health_ok_when_database_ok(monkeypatch):
    monkeypatch.setattr(health_module, "check_database", lambda: "ok")
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_health_503_when_database_down(monkeypatch):
    monkeypatch.setattr(health_module, "check_database", lambda: "error")
    response = client.get("/api/health")
    assert response.status_code == 503
    assert response.json()["status"] == "degraded"



def test_api_responses_carry_security_headers(monkeypatch):
    monkeypatch.setattr(health_module, "check_database", lambda: "ok")
    response = client.get("/api/health")
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"