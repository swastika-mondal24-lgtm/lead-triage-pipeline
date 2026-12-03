# Lead Triage Pipeline
![CI](https://github.com/swastika-mondal24-lgtm/lead-triage-pipeline/actions/workflows/ci.yml/badge.svg)

Ingests messy B2B leads (web form, CSV upload, webhook), extracts fields with an LLM,
verifies them with live DNS and HTTP checks, routes them with deterministic rules,
and sends qualified leads to a configurable outbound webhook. No login anywhere.

**Live app:** https://lead-triage-pipeline.vercel.app  
**API docs:** https://lead-triage-pipeline.vercel.app/api/docs  
**Design decisions:** [DECISIONS.md](DECISIONS.md)
## Two-minute tour

1. Open the live app. No login.
2. **Intake**: click a preset ("Qualified lead", "Needs review (Gmail)", "Spam") and submit.
3. Click **Open trace**: the routing checklist shows which gate passed or failed, then the extracted
   fields, the live DNS/website results and every pipeline step with timestamps.
4. **Intake, Bulk CSV upload**: "Download a sample CSV" (10 rows, including a duplicate, an empty row
   and a broken row), then upload it and watch each row finish.
5. **Leads, Needs Review**: edit a field, then **Approve and send**. **Settings** holds the webhook URL.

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

## Routing rules (code, not the LLM)

| Status | When |
| --- | --- |
| REJECTED | fewer than 10 letters; intent SPAM; or intent UNKNOWN with no email or domain |
| AUTO_QUALIFIED | intent SALES or PARTNERSHIP, confidence ≥ 0.75, an email in the text, and the sender verified: a non-free email domain with MX/A records, or a live website **on the email's own domain** |
| NEEDS_REVIEW | everything else: AI step failed, SUPPORT/UNKNOWN intent, low confidence, no email, free email provider, unverified domain |

A free email address never auto-qualifies, even when the text names a real company with a live website:
the website proves the company exists, not that the sender works there. Source: `backend/app/services/routing.py`.

## Edge cases handled

| Input | Behaviour |
| --- | --- |
| `raw_text` missing, empty, not a string, or invalid JSON | 400 with `{"error": {"code", "message", "field"}}` |
| Same text again (any channel, any capitals/spacing) | 200, original lead returned with `"duplicate": true` |
| AI timeout, 429, invalid JSON, both providers down | retried, then fallback provider, then saved as NEEDS_REVIEW with a Reprocess button; never lost |
| Domain does not exist or website times out (5 s) | recorded in `enrichment_errors`, pipeline continues |
| URL pointing at a private address (SSRF) | blocked for the website check and the webhook |
| Malformed CSV rows | isolated with a reason, downloadable as an errors CSV; good rows still processed |
| Prompt injection in the lead text | text is treated as data; status is decided by code; values not in the text are nulled |
| Cells starting with `= + - @` in the export | prefixed with `'` so spreadsheets do not run them |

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
| GET | `/api/leads/stats` | Lead counts per status, plus failed webhook deliveries |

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
cd backend && pytest -q                  # 117 unit tests, no database needed
TEST_DATABASE_URL=... pytest -q          # plus 12 integration tests against a throwaway Postgres (129 total)
bash examples/smoke.sh https://YOUR-APP.vercel.app   # 20 live checks against the deployed app
```

CI runs both test sets (with a Postgres service) and the frontend build on every push.
The integration tests prove the concurrency claims: ten identical requests make one lead, a double-click
approve sends one webhook, overlapping batch calls never process a row twice, and the rate counter never
goes over its limit.

## Known limitations

- CSV batches advance while the page (or any script calling `/process`) is open; there is no server-side worker on the free tier. Progress is stored, so reopening resumes.
- The webhook URL is global and anyone can change it, because there is no login by design.
- Deduplication is exact (normalised text). The same person writing different words is a new lead.
- The confidence score is the model's own estimate, not calibrated; the verification gates exist for that reason.