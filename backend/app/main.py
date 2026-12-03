
import logging
import json
import os
from pathlib import Path
import time


from dotenv import load_dotenv
from fastapi import FastAPI, Request




load_dotenv()



# Logging configuration


LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)

logger = logging.getLogger(__name__)
access_log = logging.getLogger("access")


# Import routers after loading environment variables
from app.core.context import new_request_id, request_id_var
from app.routers import batches, health, ingest, leads, settings
from app.core.errors import register_error_handlers




API_PREFIX = "/api"
APP_VERSION = "0.1.0"
SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}


# Application factory

def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""

    application = FastAPI(
        title="Lead Triage API",
        description=(
            "A B2B lead processing pipeline for structured "
            "information extraction, domain verification, "
            "lead classification and deterministic routing."
        ),
        version=APP_VERSION,
        docs_url=f"{API_PREFIX}/docs",
        redoc_url=f"{API_PREFIX}/redoc",
        openapi_url=f"{API_PREFIX}/openapi.json",
    )
    #Register centralised exception handlers
    register_error_handlers(application)

    @application.middleware("http")
    async def request_context(request: Request, call_next):
        """Give every request an ID and write a JSON log."""

        request_id = new_request_id()
        token = request_id_var.set(request_id)
        started = time.perf_counter()

        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)

        response.headers["X-Request-ID"] = request_id
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)

        access_log.info(json.dumps({
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status": response.status_code,
            "duration_ms": round(
                (time.perf_counter() - started) * 1000
            ),
        }))

        return response
    # Register application routers
    for module in (health, ingest, leads, batches, settings):
        application.include_router(
            module.router,
            prefix=API_PREFIX,
    )

   
    logger.info("Lead Triage API application initialised")

    return application


#  Application entry point


app = create_app()
