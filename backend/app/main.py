
import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI




load_dotenv()



# Logging configuration


LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)

logger = logging.getLogger(__name__)


# Import routers after loading environment variables
from app.routers import health, ingest
from app.core.errors import register_error_handlers




API_PREFIX = "/api"
APP_VERSION = "0.1.0"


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

    # Register application routers
    application.include_router(
        health.router,
        prefix=API_PREFIX,
    )

    application.include_router(
        ingest.router,
        prefix=API_PREFIX,
    )

   
    logger.info("Lead Triage API application initialised")

    return application


#  Application entry point


app = create_app()
