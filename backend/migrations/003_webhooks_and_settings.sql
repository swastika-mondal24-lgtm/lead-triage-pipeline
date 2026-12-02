-- 003: outbound webhook delivery state on each lead, and a key/value settings table.
ALTER TABLE leads
    ADD COLUMN IF NOT EXISTS webhook_status text NOT NULL DEFAULT 'NOT_SENT'
        CHECK (webhook_status IN ('NOT_SENT', 'DELIVERED', 'FAILED', 'SKIPPED')),
    ADD COLUMN IF NOT EXISTS webhook_attempts      integer NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS webhook_last_code     integer,
    ADD COLUMN IF NOT EXISTS webhook_last_response text,
    ADD COLUMN IF NOT EXISTS webhook_last_at       timestamptz;

CREATE TABLE IF NOT EXISTS settings (
    key        text PRIMARY KEY,
    value      text NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);