"""Tests against a real Postgres. They run in CI (see .github/workflows/ci.yml) and locally only if
TEST_DATABASE_URL is set. They prove the race-safety claims made in DECISIONS.md."""
import os
import pathlib
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

TEST_DB = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB, reason="TEST_DATABASE_URL not set")

GOOD_FIELDS = {"contact_name": "Neha", "email": "neha@freightpulse.com", "company_name": "FreightPulse",
               "company_domain": "freightpulse.com", "intent": "SALES", "urgency": "HIGH", "budget": None,
               "summary": "Wants automation", "confidence_score": 0.9, "missing_fields": ["budget"]}
LIVE = {"domain_valid": True, "is_free_email": False, "website_live": True, "website_status_code": 200,
        "website_title": "FreightPulse", "enrichment_errors": []}


@pytest.fixture(scope="module")
def db():
    os.environ["DATABASE_URL"] = TEST_DB
    from app.core.db import get_engine
    get_engine.cache_clear()
    engine = get_engine()
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP TABLE IF EXISTS batch_rows, batches, settings, rate_counters, leads CASCADE")
        for path in sorted((pathlib.Path(__file__).parent.parent / "migrations").glob("*.sql")):
            conn.exec_driver_sql(path.read_text())
            conn.exec_driver_sql(path.read_text())  # migrations must be safe to run twice
    yield engine


@pytest.fixture
def client(db, monkeypatch):
    from app.main import app
    from app.services import pipeline, rate_limit, ssrf
    # No real DNS in tests: names resolve to a public documentation address, IP literals to themselves.
    monkeypatch.setattr(ssrf, "resolve_host", lambda host: [host] if host[0].isdigit() else ["93.184.215.14"])
    monkeypatch.setattr(pipeline, "extract", lambda raw: (dict(GOOD_FIELDS), False, []))
    monkeypatch.setattr(pipeline, "enrich", lambda ex: (dict(LIVE), []))
    monkeypatch.setattr(rate_limit, "allow_ip", lambda ip: True)
    with db.begin() as conn:
        conn.exec_driver_sql("TRUNCATE batch_rows, batches, settings, rate_counters, leads CASCADE")
    return TestClient(app)


@pytest.fixture
def sent(monkeypatch):
    """Capture outbound webhook calls instead of sending them."""
    from app.services import webhook
    calls = []

    def fake_post(url, payload, key):
        calls.append(payload)
        time.sleep(0.05)
        return True, 200, "ok"

    monkeypatch.setattr(webhook, "post_json", fake_post)
    return calls


def test_auto_qualified_lead_fires_webhook_once(client, sent):
    client.put("/api/settings", json={"webhook_url": "https://example.com/hook"})
    r = client.post("/api/ingest", json={"source": "email", "raw_text": "Neha from FreightPulse wants a call"})
    assert r.status_code == 201 and r.json()["status"] == "AUTO_QUALIFIED"
    assert len(sent) == 1 and sent[0]["event"] == "lead.auto_qualified"
    lead = client.get(f"/api/leads/{r.json()['lead_id']}").json()
    assert lead["webhook_status"] == "DELIVERED"
    assert [e["stage"] for e in lead["trace"]] == ["received", "route", "webhook"]
    assert all(e.get("request_id") for e in lead["trace"])


def test_concurrent_identical_requests_make_one_lead(client, db):
    body = {"source": "dm", "raw_text": "Concurrent duplicate test lead for logistics"}
    with ThreadPoolExecutor(max_workers=10) as pool:
        codes = list(pool.map(lambda _: client.post("/api/ingest", json=body).status_code, range(10)))
    assert codes.count(201) == 1
    with db.begin() as conn:
        assert conn.exec_driver_sql("SELECT count(*), max(duplicate_count) FROM leads").one() == (1, 9)


def test_double_click_approve_sends_one_webhook(client, sent, monkeypatch):
    from app.services import pipeline
    monkeypatch.setattr(pipeline, "extract", lambda raw: ({**GOOD_FIELDS, "intent": "SUPPORT"}, False, []))
    client.put("/api/settings", json={"webhook_url": "https://example.com/hook"})
    lead_id = client.post("/api/ingest", json={"raw_text": "Billing bug on our account please help"}).json()["lead_id"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = sorted(pool.map(lambda _: client.post(f"/api/leads/{lead_id}/approve").status_code, range(2)))
    assert codes == [200, 409]
    assert len(sent) == 1 and sent[0]["event"] == "lead.approved"


def test_edit_is_logged_with_before_and_after(client, monkeypatch):
    from app.services import pipeline
    monkeypatch.setattr(pipeline, "extract", lambda raw: ({**GOOD_FIELDS, "intent": "SUPPORT"}, False, []))
    lead_id = client.post("/api/ingest", json={"raw_text": "Billing bug on our account please help"}).json()["lead_id"]
    r = client.patch(f"/api/leads/{lead_id}", json={"intent": "SALES", "budget": "$5k"})
    assert r.status_code == 200
    edited = [e for e in r.json()["trace"] if e["stage"] == "edited"][0]
    assert edited["changes"]["intent"] == {"before": "SUPPORT", "after": "SALES"}
    assert "budget" not in r.json()["extracted"]["missing_fields"]
    assert client.patch(f"/api/leads/{lead_id}", json={"status": "APPROVED"}).status_code == 400


def test_failed_webhook_is_logged_and_retry_works(client, monkeypatch):
    from app.services import webhook
    results = iter([(False, 500, "server error"), (True, 200, "ok")])
    monkeypatch.setattr(webhook, "post_json", lambda url, payload, key: next(results))
    client.put("/api/settings", json={"webhook_url": "https://example.com/hook"})
    lead_id = client.post("/api/ingest", json={"raw_text": "Neha from FreightPulse wants a call"}).json()["lead_id"]
    lead = client.get(f"/api/leads/{lead_id}").json()
    assert lead["status"] == "AUTO_QUALIFIED" and lead["webhook_status"] == "FAILED"
    retried = client.post(f"/api/leads/{lead_id}/retry-webhook").json()
    assert retried["webhook_status"] == "DELIVERED" and retried["webhook_attempts"] == 2


def test_unsafe_webhook_url_is_refused(client):
    r = client.put("/api/settings", json={"webhook_url": "http://169.254.169.254/latest"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "unsafe_url"


def test_rate_counter_never_exceeds_its_limit_under_concurrency(db):
    from app.services.rate_limit import try_consume
    with db.begin() as conn:
        conn.exec_driver_sql("TRUNCATE rate_counters")
    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(lambda _: try_consume("test:bucket", "minute", 5), range(20)))
    assert results.count(True) == 5


def test_llm_failure_routes_to_review_and_reprocess_recovers(client, monkeypatch):
    from app.services import pipeline
    monkeypatch.setattr(pipeline, "extract", lambda raw: (pipeline.empty_extraction(), True, []))
    lead_id = client.post("/api/ingest", json={"raw_text": "Neha from FreightPulse wants a call"}).json()["lead_id"]
    assert client.get(f"/api/leads/{lead_id}").json()["status"] == "NEEDS_REVIEW"
    monkeypatch.setattr(pipeline, "extract", lambda raw: (dict(GOOD_FIELDS), False, []))
    assert client.post(f"/api/leads/{lead_id}/reprocess").json()["status"] == "AUTO_QUALIFIED"
    assert client.post(f"/api/leads/{lead_id}/reprocess").status_code == 409


def test_batch_end_to_end_with_overlapping_process_calls(client, monkeypatch):
    from app.services import batches
    monkeypatch.setattr(batches.rate_limit, "llm_capacity_now", lambda providers: (3, 0))
    csv_bytes = (b"source,raw_text\n" + b"".join(f"email,Lead number {i} wants a quote\n".encode() for i in range(7))
                 + b"form,\nform,Lead number 0 wants a quote\n")
    created = client.post("/api/batches?filename=t.csv", content=csv_bytes, headers={"Content-Type": "text/csv"}).json()
    assert created["total_rows"] == 9 and created["invalid"] == 1
    batch_id = created["batch_id"]

    seen, lock = [], threading.Lock()
    real = batches.process_lead

    def counting(lead, channel):
        with lock:
            seen.append(lead["raw_text"])
        return real(lead, channel)

    monkeypatch.setattr(batches, "process_lead", counting)
    with ThreadPoolExecutor(max_workers=3) as pool:  # three tabs pressing "process" at once
        for _ in range(4):
            list(pool.map(lambda _: client.post(f"/api/batches/{batch_id}/process"), range(3)))
    final = client.get(f"/api/batches/{batch_id}").json()
    assert final["counts"]["DONE"] == 8 and final["counts"]["INVALID"] == 1
    assert len(seen) == 8                       # no row was processed twice
    assert sum(r["duplicate"] for r in final["rows"]) == 1   # in-file duplicate detected
    errors = client.get(f"/api/batches/{batch_id}/errors.csv").text
    assert "raw_text is empty" in errors


def test_batch_waits_when_ai_capacity_is_full(client, monkeypatch):
    from app.services import batches
    monkeypatch.setattr(batches, "default_providers", lambda: [type("P", (), {"name": "gemini", "configured": True})()])
    monkeypatch.setattr(batches.rate_limit, "llm_capacity_now", lambda providers: (0, 17))
    batch_id = client.post("/api/batches", content=b"source,raw_text\nemail,hello there team\n").json()["batch_id"]
    r = client.post(f"/api/batches/{batch_id}/process").json()
    assert r["waiting"] is True and r["retry_after_seconds"] == 17 and r["counts"]["QUEUED"] == 1


def test_export_respects_filter_and_blocks_formulas(client, monkeypatch):
    from app.services import pipeline
    monkeypatch.setattr(pipeline, "extract", lambda raw: ({**GOOD_FIELDS, "contact_name": "=cmd()"}, False, []))
    client.post("/api/ingest", json={"raw_text": "Neha from FreightPulse wants a call"})
    text = client.get("/api/leads/export.csv?status=AUTO_QUALIFIED").text
    assert "'=cmd()" in text and text.count("\n") == 2
    assert client.get("/api/leads/export.csv?status=REJECTED").text.count("\n") == 1
    assert client.get("/api/leads?status=bogus").status_code == 400

def test_stats_count_each_status_and_route_event_has_checklist(client, monkeypatch):
    from app.services import pipeline
    client.post("/api/ingest", json={"raw_text": "Neha from FreightPulse wants a call"})
    monkeypatch.setattr(pipeline, "extract", lambda raw: ({**GOOD_FIELDS, "intent": "SUPPORT"}, False, []))
    lead_id = client.post("/api/ingest", json={"raw_text": "Billing bug on our account please help"}).json()["lead_id"]
    stats = client.get("/api/leads/stats").json()
    assert stats["ALL"] == 2 and stats["AUTO_QUALIFIED"] == 1 and stats["NEEDS_REVIEW"] == 1
    assert stats["webhook_failed"] == 0
    route_event = [e for e in client.get(f"/api/leads/{lead_id}").json()["trace"] if e["stage"] == "route"][0]
    intent_check = route_event["checks"][0]
    assert intent_check["passed"] is False and intent_check["detail"] == "SUPPORT"