# Lead Triage Pipeline

Ingests messy B2B leads (web form, CSV upload, webhook), extracts fields with an LLM,
verifies them with live DNS and HTTP checks, routes them with deterministic rules,
and sends qualified leads to a configurable outbound webhook. No login anywhere.

**Live app:** https://lead-triage-pipeline.vercel.app  
**API docs:** https://lead-triage-pipeline.vercel.app/api/docs  
**Design decisions:** [DECISIONS.md](DECISIONS.md)

## Try the webhook

```bash
curl -X POST https://lead-triage-pipeline.vercel.app/api/ingest \
  -H "Content-Type: application/json" \
  -d '{"source":"email","raw_text":"Hey team, I am Rohan from Acme Logistics (rohan@acmelogistics.io). Looking to automate invoice processing ASAP. Budget around $8k, need something live next month."}'
```

Returns `201` with `lead_id`, `status`, `extracted`, `enrichment` and `routing_reason`.
Sending the same text again returns the original lead with `"duplicate": true` (`200`).
`raw_text` missing, empty or not a string returns `400` with `{"error": {"code", "message", "field"}}`.

Upload a CSV from the command line:

```bash
curl -X POST "https://lead-triage-pipeline.vercel.app/api/batches?filename=leads.csv" \
  -H "Content-Type: text/csv" --data-binary @frontend/public/sample-leads.csv
# then call POST /api/batches/<batch_id>/process until "finished": true (the dashboard does this for you)
```

## How it works

```mermaid
flowchart LR
    A[Form / CSV row / POST /api/ingest] --> B[Validate + pre-filter]
    B --> C{Same text seen before?}
    C -- yes --> D[Return original lead, log duplicate]
    C -- no --> E[LLM extraction<br/>Gemini, then fallback<br/>Pydantic-validated]
    E --> F[Live enrichment<br/>DNS/MX + website, SSRF-guarded]
    F --> G[Deterministic routing rules]
    G --> H[(Neon Postgres<br/>lead + audit trace)]
    G -- AUTO_QUALIFIED or APPROVED --> I[Outbound webhook]
```

The LLM only fills fields. Every decision (dedupe, verification, status, webhook) is plain, tested code.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/ingest` | Submit one lead (JSON `source`, `raw_text`, optional `external_id`) |
| GET | `/api/leads?status=ALL` | List leads (ALL, AUTO_QUALIFIED, NEEDS_REVIEW, APPROVED, REJECTED) |
| GET | `/api/leads/{id}` | Full lead with extracted fields, enrichment, webhook state and trace |
| PATCH | `/api/leads/{id}` | Edit extracted fields of a NEEDS_REVIEW lead |
| POST | `/api/leads/{id}/approve` and `/reject` | Review decision (approve fires the webhook) |
| POST | `/api/leads/{id}/retry-webhook` | Re-send a failed delivery |
| POST | `/api/leads/{id}/reprocess` | Re-run AI extraction for a lead whose AI step failed |
| GET | `/api/leads/export.csv?status=` | CSV export of the filtered view |
| POST | `/api/batches` | Upload a CSV (body = file, `Content-Type: text/csv`) |
| POST | `/api/batches/{id}/process` | Process the next chunk of rows |
| GET | `/api/batches/{id}` and `/errors.csv` | Batch progress and the invalid-rows report |
| GET/PUT | `/api/settings` | Outbound webhook URL |
| GET | `/api/health` | API and database status |

## Stack

FastAPI (Python 3.12), React + TypeScript + Vite + Tailwind, Neon Postgres, Gemini plus a swappable fallback (OpenRouter by default) over plain HTTP,
deployed as one Vercel project (frontend at `/`, API at `/api/*`).

## Run locally

```bash
cd backend && python -m venv .venv && source .venv/bin/activate   # Windows Git Bash: source .venv/Scripts/activate
pip install -r requirements-dev.txt
cp .env.example .env            # fill in DATABASE_URL and the AI keys
python scripts/migrate.py       # create or update the tables
uvicorn app.main:app --reload --port 8000
# second terminal
cd frontend && npm install && npm run dev
```

## Tests

```bash
cd backend && pytest -q                  # unit tests, no database needed
TEST_DATABASE_URL=... pytest -q          # plus integration tests against a throwaway Postgres
bash examples/smoke.sh https://lead-triage-pipeline.vercel.app   # live checks against the deployed app
```

CI runs both test sets (with a Postgres service) and the frontend build on every push.