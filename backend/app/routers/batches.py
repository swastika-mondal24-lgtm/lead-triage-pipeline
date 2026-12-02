import uuid

from fastapi import APIRouter, Request
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from app.core.errors import ApiError
from app.routers.ingest import enforce_ip_limit
from app.services import batches
from app.services.csv_tools import MAX_UPLOAD_BYTES, parse_leads_csv, to_csv

router = APIRouter(tags=["batches"])


def _batch_id(batch_id: str) -> str:
    try:
        return str(uuid.UUID(batch_id))
    except ValueError:
        raise ApiError(404, "not_found", "No batch with that id.") from None


def _require(batch_id: str) -> str:
    batch_id = _batch_id(batch_id)
    if batches.get_batch(batch_id) is None:
        raise ApiError(404, "not_found", "No batch with that id.")
    return batch_id


@router.post("/batches", status_code=201)
async def create_batch(request: Request, filename: str | None = None) -> dict:
    """Body = the raw CSV file (Content-Type: text/csv). Validates everything before anything is processed."""
    data = await request.body()
    if len(data) > MAX_UPLOAD_BYTES:
        raise ApiError(413, "file_too_large", f"CSV must be under {MAX_UPLOAD_BYTES // 1000} KB.")
    rows = parse_leads_csv(data)
    await run_in_threadpool(enforce_ip_limit, request)
    batch_id = await run_in_threadpool(batches.create_batch, filename, rows)
    invalid = [{"row_number": r["row_number"], "error": r["error"]} for r in rows if not r["valid"]]
    return {"batch_id": batch_id, "total_rows": len(rows), "queued": len(rows) - len(invalid),
            "invalid": len(invalid), "invalid_rows": invalid}


@router.get("/batches/{batch_id}")
def get_batch(batch_id: str) -> dict:
    batch = batches.get_batch(_batch_id(batch_id))
    if batch is None:
        raise ApiError(404, "not_found", "No batch with that id.")
    return batch


@router.post("/batches/{batch_id}/process")
def process(batch_id: str) -> dict:
    """Process the next few rows. The browser calls this repeatedly until counts show nothing queued."""
    batch_id = _require(batch_id)
    result = batches.process_chunk(batch_id)
    counts = result["counts"]
    result["finished"] = counts["QUEUED"] == 0 and counts["PROCESSING"] == 0
    return result


@router.post("/batches/{batch_id}/retry-failed")
def retry_failed(batch_id: str) -> dict:
    batch_id = _require(batch_id)
    return {"requeued": batches.retry_failed(batch_id), "counts": batches.counts(batch_id)}


@router.get("/batches/{batch_id}/errors.csv")
def errors_csv(batch_id: str) -> Response:
    batch_id = _require(batch_id)
    rows = [[r["row_number"], r["error"], r["source"], r["raw_text"]] for r in batches.invalid_rows(batch_id)]
    return Response(to_csv(["line", "error", "source", "raw_text"], rows), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="batch-{batch_id[:8]}-errors.csv"'})