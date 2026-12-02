-- 002: shared counters for rate limits (LLM calls per minute/day, ingest calls per IP per hour).
-- Serverless instances share no memory, so the count must live in the database.
CREATE TABLE IF NOT EXISTS rate_counters (
    bucket       text        NOT NULL,   -- e.g. 'llm:gemini:minute' or 'ip:<hash>:hour'
    window_start timestamptz NOT NULL,   -- start of the minute / hour / day being counted
    count        integer     NOT NULL,
    PRIMARY KEY (bucket, window_start)
);