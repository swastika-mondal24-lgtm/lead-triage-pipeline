from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.services.intake import parse_ingest_body
from app.services.pipeline import process_lead

router = APIRouter(tags=["ingest"])


@router.post("/ingest")
async def ingest(request: Request) -> JSONResponse:
    body = await request.body()  # raw bytes, so we write every error message ourselves
    lead = parse_ingest_body(body)
    # The pipeline uses blocking database calls; run it off the async event loop.
    response, http_status = await run_in_threadpool(process_lead, lead, "api")
    return JSONResponse(response, status_code=http_status)