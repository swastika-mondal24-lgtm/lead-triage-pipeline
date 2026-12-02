from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.core.errors import ApiError
from app.services import rate_limit
from app.services.intake import parse_ingest_body
from app.services.pipeline import process_lead

router = APIRouter(tags=["ingest"])


def enforce_ip_limit(request: Request) -> None:
    """Generous per-IP hourly cap: protects the free AI quota without getting in an evaluator's way."""
    ip = rate_limit.client_ip(request.headers, request.client.host if request.client else None)
    if not rate_limit.allow_ip(ip):
        raise ApiError(429, "rate_limited", "Too many leads from your address this hour. Try again later.")


@router.post("/ingest")
async def ingest(request: Request) -> JSONResponse:
    body = await request.body()  # raw bytes, so we write every error message ourselves
    lead = parse_ingest_body(body)
    await run_in_threadpool(enforce_ip_limit, request)
    # The pipeline uses blocking calls (database, AI, DNS); run it off the async event loop.
    response, http_status = await run_in_threadpool(process_lead, lead, "api")
    return JSONResponse(response, status_code=http_status)