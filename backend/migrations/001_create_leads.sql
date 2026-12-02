-- 001: the leads table. One row per unique lead text.
CREATE TABLE IF NOT EXISTS leads (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),

    -- what came in
    source          text NOT NULL
                    CHECK (source IN ('email', 'form', 'dm', 'transcript', 'unknown')),
    external_id     text,
    raw_text        text NOT NULL,
    raw_hash        text NOT NULL UNIQUE,   -- SHA-256 of normalised text; UNIQUE makes dedupe race-safe

    -- what the pipeline decided
    status          text NOT NULL DEFAULT 'PROCESSING'
                    CHECK (status IN ('PROCESSING', 'AUTO_QUALIFIED', 'NEEDS_REVIEW',
                                      'REJECTED', 'APPROVED')),
    extracted       jsonb,
    enrichment      jsonb,
    routing_reason  text,
    llm_failed      boolean NOT NULL DEFAULT false,

    -- audit
    duplicate_count integer NOT NULL DEFAULT 0,
    trace           jsonb NOT NULL DEFAULT '[]'::jsonb
);

-- The dashboard lists leads by status, newest first.
CREATE INDEX IF NOT EXISTS leads_status_created_idx ON leads (status, created_at DESC);