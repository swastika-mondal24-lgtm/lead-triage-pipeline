-- 004: CSV batches. Every row is stored, so progress survives a page refresh
-- and a crashed request can be resumed.
CREATE TABLE IF NOT EXISTS batches (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at   timestamptz NOT NULL DEFAULT now(),
    filename     text,
    total_rows   integer NOT NULL,
    invalid_rows integer NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS batch_rows (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    batch_id    uuid NOT NULL REFERENCES batches (id) ON DELETE CASCADE,
    row_number  integer NOT NULL,            -- line number in the file, header = 1
    source      text,
    raw_text    text,
    external_id text,
    status      text NOT NULL
                CHECK (status IN ('INVALID', 'QUEUED', 'PROCESSING', 'DONE', 'FAILED')),
    error       text,
    lead_id     uuid REFERENCES leads (id),
    lead_status text,
    duplicate   boolean NOT NULL DEFAULT false,
    attempts    integer NOT NULL DEFAULT 0,
    claimed_at  timestamptz,
    updated_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (batch_id, row_number)
);

CREATE INDEX IF NOT EXISTS batch_rows_claim_idx ON batch_rows (batch_id, status, row_number);