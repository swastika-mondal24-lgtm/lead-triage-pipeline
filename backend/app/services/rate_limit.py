"""Fixed-window rate limits stored in Postgres, shared by every serverless instance."""
import hashlib

from sqlalchemy import text

from app.core import config
from app.core.db import get_engine

# One statement: create the counter for this window, or add 1 only while under the limit.
# Postgres runs it atomically, so two requests can never both take the last slot.
CONSUME_SQL = text("""
    INSERT INTO rate_counters (bucket, window_start, count)
    VALUES (:bucket, date_trunc(:unit, now()), 1)
    ON CONFLICT (bucket, window_start)
    DO UPDATE SET count = rate_counters.count + 1
    WHERE rate_counters.count < :limit
    RETURNING count
""")
USAGE_SQL = text("""
    SELECT bucket, count FROM rate_counters
    WHERE (bucket LIKE :minute_pattern
           AND window_start = date_trunc('minute', now()))
       OR (bucket LIKE :day_pattern
           AND window_start = date_trunc('day', now()))
""").bindparams(
    minute_pattern="llm:%:minute",
    day_pattern="llm:%:day",
)


SECONDS_TO_NEXT_MINUTE_SQL = text("SELECT 60 - EXTRACT(SECOND FROM now())::int")


def try_consume(bucket: str, unit: str, limit: int) -> bool:
    """Take one slot in the current minute/hour/day window. False when the window is full."""
    if limit <= 0:
        return False
    with get_engine().begin() as conn:
        row = conn.execute(CONSUME_SQL, {"bucket": bucket, "unit": unit, "limit": limit}).first()
    return row is not None


def try_consume_llm(provider: str) -> bool:
    limits = config.LLM_LIMITS[provider]
    # Day first: if today's quota is gone there is no point using a minute slot.
    return (try_consume(f"llm:{provider}:day", "day", limits["day"])
            and try_consume(f"llm:{provider}:minute", "minute", limits["minute"]))


def llm_capacity_now(providers: list[str]) -> tuple[int, int]:
    """(LLM calls still free this minute across configured providers, seconds until the next minute)."""
    with get_engine().begin() as conn:
        used = {row.bucket: row.count for row in conn.execute(USAGE_SQL)}
        wait = conn.execute(SECONDS_TO_NEXT_MINUTE_SQL).scalar_one()
    free = 0
    for provider in providers:
        limits = config.LLM_LIMITS[provider]
        if used.get(f"llm:{provider}:day", 0) >= limits["day"]:
            continue
        free += max(0, limits["minute"] - used.get(f"llm:{provider}:minute", 0))
    return free, max(1, int(wait))


def client_ip(headers, fallback: str | None) -> str:
    """Vercel puts the caller's address in x-real-ip / x-forwarded-for."""
    forwarded = headers.get("x-forwarded-for", "")
    return headers.get("x-real-ip") or (forwarded.split(",")[0].strip() if forwarded else "") or fallback or "unknown"


def allow_ip(ip: str) -> bool:
    """Per-IP hourly cap. We store a hash, never the raw IP address."""
    ip_hash = hashlib.sha256(ip.encode()).hexdigest()[:16]
    return try_consume(f"ip:{ip_hash}:hour", "hour", config.INGEST_PER_IP_PER_HOUR)