"""All SQL for the leads and settings tables, in one place."""
import json

from sqlalchemy import text

from app.core.db import get_engine

LEAD_COLUMNS = """id, created_at, updated_at, source, external_id, raw_text, status, extracted, enrichment,
    routing_reason, llm_failed, duplicate_count, trace, webhook_status, webhook_attempts,
    webhook_last_code, webhook_last_response, webhook_last_at"""

# ON CONFLICT makes dedupe safe even when two identical requests arrive at the same moment.
INSERT_SQL = text("""
    INSERT INTO leads (source, external_id, raw_text, raw_hash, trace)
    VALUES (:source, :external_id, :raw_text, :raw_hash, CAST(:trace AS jsonb))
    ON CONFLICT (raw_hash) DO NOTHING
    RETURNING id
""")

# trace || event appends in one statement, so concurrent appends never overwrite each other.
DUPLICATE_SQL = text("""
    UPDATE leads
    SET duplicate_count = duplicate_count + 1,
        trace = trace || CAST(:event AS jsonb),
        updated_at = now()
    WHERE raw_hash = :raw_hash
    RETURNING id, status, extracted, enrichment, routing_reason
""")

SAVE_SQL = text("""
    UPDATE leads
    SET status = :status,
        extracted = CAST(:extracted AS jsonb),
        enrichment = CAST(:enrichment AS jsonb),
        routing_reason = :routing_reason,
        llm_failed = :llm_failed,
        trace = trace || CAST(:events AS jsonb),
        updated_at = now()
    WHERE id = :id
""")

APPEND_TRACE_SQL = text("""
    UPDATE leads SET trace = trace || CAST(:events AS jsonb), updated_at = now() WHERE id = :id
""")

# Conditional update: only a lead that is STILL in NEEDS_REVIEW can change. A double click, or two
# reviewers at once, means the second request matches no row and gets a 409, so only one webhook fires.
DECIDE_SQL = text("""
    UPDATE leads
    SET status = :new_status, trace = trace || CAST(:event AS jsonb), updated_at = now()
    WHERE id = :id AND status = 'NEEDS_REVIEW'
    RETURNING id
""")

EDIT_SQL = text("""
    UPDATE leads
    SET extracted = CAST(:extracted AS jsonb), trace = trace || CAST(:event AS jsonb), updated_at = now()
    WHERE id = :id AND status = 'NEEDS_REVIEW'
    RETURNING id
""")

# Reprocess is allowed for leads whose AI step failed, or that got stuck (the function died mid-way).
CLAIM_REPROCESS_SQL = text("""
    UPDATE leads
    SET status = 'PROCESSING', trace = trace || CAST(:event AS jsonb), updated_at = now()
    WHERE id = :id
      AND ((status = 'NEEDS_REVIEW' AND llm_failed)
           OR (status = 'PROCESSING' AND updated_at < now() - interval '2 minutes'))
    RETURNING raw_text
""")

WEBHOOK_RESULT_SQL = text("""
    UPDATE leads
    SET webhook_status = :webhook_status,
        webhook_attempts = webhook_attempts + :attempted,
        webhook_last_code = :code,
        webhook_last_response = :response,
        webhook_last_at = now(),
        trace = trace || CAST(:event AS jsonb),
        updated_at = now()
    WHERE id = :id
""")

STATUS_FILTERS = {"AUTO_QUALIFIED", "NEEDS_REVIEW", "APPROVED", "REJECTED", "PROCESSING"}


def _dumps(value) -> str:
    return json.dumps(value, default=str)


def insert_new(*, source, external_id, raw_text, raw_hash, first_event) -> str | None:
    """Insert a lead. Return its id, or None if the same text already exists."""
    with get_engine().begin() as conn:
        row = conn.execute(INSERT_SQL, {
            "source": source, "external_id": external_id, "raw_text": raw_text,
            "raw_hash": raw_hash, "trace": _dumps([first_event]),
        }).first()
    return str(row.id) if row else None


def record_duplicate(raw_hash: str, event: dict) -> dict:
    with get_engine().begin() as conn:
        row = conn.execute(DUPLICATE_SQL, {"raw_hash": raw_hash, "event": _dumps(event)}).mappings().one()
    return dict(row)


def save_result(lead_id, *, status, extracted, enrichment, routing_reason, llm_failed, events) -> None:
    with get_engine().begin() as conn:
        conn.execute(SAVE_SQL, {
            "id": lead_id, "status": status, "extracted": _dumps(extracted),
            "enrichment": _dumps(enrichment), "routing_reason": routing_reason,
            "llm_failed": llm_failed, "events": _dumps(events),
        })


def append_trace(lead_id: str, events: list[dict]) -> None:
    with get_engine().begin() as conn:
        conn.execute(APPEND_TRACE_SQL, {"id": lead_id, "events": _dumps(events)})


def get_lead(lead_id: str) -> dict | None:
    with get_engine().begin() as conn:
        row = conn.execute(text(f"SELECT {LEAD_COLUMNS} FROM leads WHERE id = :id"), {"id": lead_id}).mappings().first()
    return dict(row) if row else None


def list_leads(status: str | None, limit: int, offset: int) -> tuple[list[dict], int]:
    where = "WHERE status = :status" if status else ""
    params = {"status": status, "limit": limit, "offset": offset}
    with get_engine().begin() as conn:
        rows = conn.execute(text(f"""
            SELECT id, created_at, source, status, extracted, enrichment, routing_reason, llm_failed,
                   duplicate_count, webhook_status
            FROM leads {where} ORDER BY created_at DESC LIMIT :limit OFFSET :offset
        """), params).mappings().all()
        total = conn.execute(text(f"SELECT count(*) FROM leads {where}"), params).scalar_one()
    return [dict(r) for r in rows], total


def iter_leads_for_export(status: str | None, max_rows: int = 5000) -> list[dict]:
    where = "WHERE status = :status" if status else ""
    with get_engine().begin() as conn:
        rows = conn.execute(text(f"SELECT {LEAD_COLUMNS} FROM leads {where} ORDER BY created_at DESC LIMIT :n"),
                            {"status": status, "n": max_rows}).mappings().all()
    return [dict(r) for r in rows]


def decide(lead_id: str, new_status: str, event: dict) -> bool:
    with get_engine().begin() as conn:
        row = conn.execute(DECIDE_SQL, {"id": lead_id, "new_status": new_status, "event": _dumps(event)}).first()
    return row is not None


def save_edit(lead_id: str, extracted: dict, event: dict) -> bool:
    with get_engine().begin() as conn:
        row = conn.execute(EDIT_SQL, {"id": lead_id, "extracted": _dumps(extracted), "event": _dumps(event)}).first()
    return row is not None


def claim_reprocess(lead_id: str, event: dict) -> str | None:
    with get_engine().begin() as conn:
        row = conn.execute(CLAIM_REPROCESS_SQL, {"id": lead_id, "event": _dumps(event)}).first()
    return row.raw_text if row else None


def save_webhook_result(lead_id: str, *, webhook_status: str, attempted: bool, code, response, event) -> None:
    with get_engine().begin() as conn:
        conn.execute(WEBHOOK_RESULT_SQL, {
            "id": lead_id, "webhook_status": webhook_status, "attempted": 1 if attempted else 0,
            "code": code, "response": response, "event": _dumps(event),
        })


def get_setting(key: str) -> str | None:
    with get_engine().begin() as conn:
        return conn.execute(text("SELECT value FROM settings WHERE key = :key"), {"key": key}).scalar_one_or_none()


def set_setting(key: str, value: str | None) -> None:
    with get_engine().begin() as conn:
        if value is None:
            conn.execute(text("DELETE FROM settings WHERE key = :key"), {"key": key})
        else:
            conn.execute(text("""
                INSERT INTO settings (key, value) VALUES (:key, :value)
                ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()
            """), {"key": key, "value": value})

def status_counts() -> dict:
    """Lead counts per status, plus failed webhook deliveries, for the dashboard tabs."""
    with get_engine().begin() as conn:
        rows = conn.execute(text("SELECT status, count(*) AS n FROM leads GROUP BY status")).all()
        failed = conn.execute(text("SELECT count(*) FROM leads WHERE webhook_status = 'FAILED'")).scalar_one()
    counts = {s: 0 for s in ("PROCESSING", "AUTO_QUALIFIED", "NEEDS_REVIEW", "APPROVED", "REJECTED")}
    counts.update({row.status: row.n for row in rows})
    return {"ALL": sum(counts.values()), **counts, "webhook_failed": failed}