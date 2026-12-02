import os
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.pool import NullPool


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Create the database engine once, on first use (not at import time)."""
    url = os.environ["DATABASE_URL"]

    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    return create_engine(
        url,
        # Serverless functions are frozen between requests, so held connections go stale.
        # Neon's pooler does the pooling; we open a fresh connection per request.
        poolclass=NullPool,
        # We do not use server-side prepared statements: the pooler can hand each
        # statement to a different server connection.
        connect_args={"prepare_threshold": None},
    )