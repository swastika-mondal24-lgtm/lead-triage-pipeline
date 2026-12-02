from fastapi.testclient import TestClient

from app.main import app
from app.routers import ingest as ingest_module

client = TestClient(app)


def test_missing_raw_text_gives_400_json():
    response = client.post("/api/ingest", json={"source": "email"})
    assert response.status_code == 400
    assert response.json()["error"]["field"] == "raw_text"


def test_non_string_raw_text_gives_400():
    response = client.post("/api/ingest", json={"raw_text": 123})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_type"


def test_malformed_json_gives_400():
    response = client.post("/api/ingest", content=b"{oops", headers={"Content-Type": "application/json"})
    assert response.status_code == 400


def test_valid_lead_reaches_pipeline(monkeypatch):
    seen = {}

    def fake_process(lead, channel):
        seen.update(lead=lead, channel=channel)
        return {"lead_id": "abc", "status": "NEEDS_REVIEW"}, 201

    monkeypatch.setattr(ingest_module, "process_lead", fake_process)
    monkeypatch.setattr(ingest_module.rate_limit, "allow_ip", lambda ip: True)
    response = client.post("/api/ingest", json={"source": "Email", "raw_text": "Need a quote please"})
    assert response.status_code == 201
    assert seen == {"lead": {"source": "email", "raw_text": "Need a quote please", "external_id": None},
                    "channel": "api"}
    
def test_every_response_carries_a_request_id():
    response = client.post("/api/ingest", json={})
    assert len(response.headers["X-Request-ID"]) == 12


def test_ip_over_the_hourly_cap_gets_429(monkeypatch):
    monkeypatch.setattr(ingest_module.rate_limit, "allow_ip", lambda ip: False)
    response = client.post("/api/ingest", json={"raw_text": "Need a quote please"})
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "rate_limited"
    