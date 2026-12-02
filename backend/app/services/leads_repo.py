import json

from sqlalchemy import text

from app.core.db import get_engine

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


def insert_new(*, source, external_id, raw_text, raw_hash, first_event) -> str | None:
    """Insert a lead. Return its id, or None if the same text already exists."""
    with get_engine().begin() as conn:
        row = conn.execute(INSERT_SQL, {
            "source": source, "external_id": external_id, "raw_text": raw_text,
            "raw_hash": raw_hash, "trace": json.dumps([first_event]),
        }).first()
    return str(row.id) if row else None


def record_duplicate(raw_hash: str, event: dict) -> dict:
    with get_engine().begin() as conn:
        row = conn.execute(DUPLICATE_SQL, {"raw_hash": raw_hash, "event": json.dumps(event)}).mappings().one()
    return dict(row)


def save_result(lead_id, *, status, extracted, enrichment, routing_reason, llm_failed, events) -> None:
    with get_engine().begin() as conn:
        conn.execute(SAVE_SQL, {
            "id": lead_id, "status": status, "extracted": json.dumps(extracted),
            "enrichment": json.dumps(enrichment), "routing_reason": routing_reason,
            "llm_failed": llm_failed, "events": json.dumps(events),
        })