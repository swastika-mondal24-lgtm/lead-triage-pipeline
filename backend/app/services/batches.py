"""CSV batches: store rows first, then process them in small chunks that the browser asks for.

Why chunks: a serverless function cannot keep working after its response, so there is no
background worker. Each POST /process call claims up to CHUNK_SIZE queued rows (FOR UPDATE
SKIP LOCKED, so two overlapping calls never take the same row), runs them two at a time,
and returns progress. State lives in Postgres, so a page refresh just resumes.
"""
import contextvars
import logging
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import text

from app.core.db import get_engine
from app.services import rate_limit
from app.services.llm_clients import default_providers
from app.services.pipeline import process_lead

logger = logging.getLogger(__name__)
CHUNK_SIZE = 3
WORKERS = 2
STALE_CLAIM = "2 minutes"

CLAIM_SQL = text(f"""
    UPDATE batch_rows
    SET status = 'PROCESSING', claimed_at = now(), attempts = attempts + 1, updated_at = now()
    WHERE id IN (
        SELECT id FROM batch_rows
        WHERE batch_id = :batch_id
          AND (status = 'QUEUED'
               OR (status = 'PROCESSING' AND claimed_at < now() - interval '{STALE_CLAIM}'))
        ORDER BY row_number
        LIMIT :limit
        FOR UPDATE SKIP LOCKED
    )
    RETURNING id, row_number, source, raw_text, external_id
""")

COUNTS_SQL = text("SELECT status, count(*) AS n FROM batch_rows WHERE batch_id = :batch_id GROUP BY status")


def create_batch(filename: str | None, rows: list[dict]) -> str:
    invalid = sum(1 for r in rows if not r["valid"])
    with get_engine().begin() as conn:  # one transaction: all rows saved, or none
        batch_id = conn.execute(text("""
            INSERT INTO batches (filename, total_rows, invalid_rows) VALUES (:f, :t, :i) RETURNING id
        """), {"f": (filename or "upload.csv")[:200], "t": len(rows), "i": invalid}).scalar_one()
        conn.execute(text("""
            INSERT INTO batch_rows (batch_id, row_number, source, raw_text, external_id, status, error)
            VALUES (:batch_id, :row_number, :source, :raw_text, :external_id, :status, :error)
        """), [{"batch_id": batch_id, "row_number": r["row_number"], "source": r["source"],
                "raw_text": r["raw_text"], "external_id": r["external_id"],
                "status": "QUEUED" if r["valid"] else "INVALID", "error": r["error"]} for r in rows])
    return str(batch_id)


def counts(batch_id: str) -> dict:
    with get_engine().begin() as conn:
        found = {row.status: row.n for row in conn.execute(COUNTS_SQL, {"batch_id": batch_id})}
    result = {s: found.get(s, 0) for s in ("QUEUED", "PROCESSING", "DONE", "FAILED", "INVALID")}
    result["total"] = sum(result.values())
    return result


def get_batch(batch_id: str) -> dict | None:
    with get_engine().begin() as conn:
        batch = conn.execute(text("SELECT id, created_at, filename, total_rows, invalid_rows FROM batches WHERE id = :id"),
                             {"id": batch_id}).mappings().first()
        if batch is None:
            return None
        rows = conn.execute(text("""
            SELECT row_number, source, left(raw_text, 120) AS preview, external_id, status, error,
                   lead_id, lead_status, duplicate, attempts
            FROM batch_rows WHERE batch_id = :id ORDER BY row_number
        """), {"id": batch_id}).mappings().all()
    return {**dict(batch), "rows": [dict(r) for r in rows], "counts": counts(batch_id)}


def _finish_row(row_id, *, status, error=None, lead_id=None, lead_status=None, duplicate=False) -> None:
    with get_engine().begin() as conn:
        conn.execute(text("""
            UPDATE batch_rows
            SET status = :status, error = :error, lead_id = :lead_id, lead_status = :lead_status,
                duplicate = :duplicate, updated_at = now()
            WHERE id = :id
        """), {"id": row_id, "status": status, "error": error, "lead_id": lead_id,
               "lead_status": lead_status, "duplicate": duplicate})


def _process_row(row) -> dict:
    """Run one row through the same pipeline as /api/ingest. Infrastructure errors mark the row FAILED."""
    try:
        body, _ = process_lead({"source": row.source, "raw_text": row.raw_text, "external_id": row.external_id}, "csv")
        _finish_row(row.id, status="DONE", lead_id=body["lead_id"], lead_status=body["status"],
                    duplicate=body["duplicate"])
        return {"row_number": row.row_number, "status": "DONE", "lead_status": body["status"]}
    except Exception as exc:
        logger.exception("batch row %s failed", row.id)
        _finish_row(row.id, status="FAILED", error=f"processing error ({type(exc).__name__}); retry later")
        return {"row_number": row.row_number, "status": "FAILED"}


def process_chunk(batch_id: str) -> dict:
    """Claim and process the next few rows. Waits (does nothing) when the AI rate limit is full."""
    providers = [p.name for p in default_providers() if p.configured]
    capacity, wait_seconds = rate_limit.llm_capacity_now(providers) if providers else (CHUNK_SIZE, 0)
    limit = min(CHUNK_SIZE, capacity)
    if limit == 0:
        return {"processed": [], "waiting": True, "retry_after_seconds": wait_seconds, "counts": counts(batch_id)}

    with get_engine().begin() as conn:
        claimed = conn.execute(CLAIM_SQL, {"batch_id": batch_id, "limit": limit}).all()

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        # copy_context keeps the request id, so trace events still name the HTTP request
        futures = [pool.submit(contextvars.copy_context().run, _process_row, row) for row in claimed]
        processed = [f.result() for f in futures]
    return {"processed": processed, "waiting": False, "retry_after_seconds": 0, "counts": counts(batch_id)}


def retry_failed(batch_id: str) -> int:
    with get_engine().begin() as conn:
        result = conn.execute(text("""
            UPDATE batch_rows SET status = 'QUEUED', error = NULL, updated_at = now()
            WHERE batch_id = :id AND status = 'FAILED'
        """), {"id": batch_id})
    return result.rowcount


def invalid_rows(batch_id: str) -> list[dict]:
    with get_engine().begin() as conn:
        rows = conn.execute(text("""
            SELECT row_number, error, source, raw_text FROM batch_rows
            WHERE batch_id = :id AND status IN ('INVALID', 'FAILED') ORDER BY row_number
        """), {"id": batch_id}).mappings().all()
    return [dict(r) for r in rows]