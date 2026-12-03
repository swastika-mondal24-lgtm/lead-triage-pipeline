# Design decisions

**Most important decision: the LLM only fills fields; code decides.** Dedupe, verification, status and webhook are tested code, so prompt injection can only produce wrong fields, which must still appear in the text and pass live DNS/HTTP checks. Vercel (React + FastAPI) and Neon Postgres; form, CSV and webhook share one `process_lead` with a per-lead trace.

**1. CSV concurrency.** Rows are stored first (`QUEUED` or `INVALID` with a reason); the browser calls `/process`, which claims ≤3 rows with `FOR UPDATE SKIP LOCKED` and runs 2 in parallel. LLM calls are counted per minute/day in Postgres; when full, the UI pauses instead of failing rows.<br>
**2. Dedupe.** SHA-256 of normalised text, `UNIQUE` index, `ON CONFLICT DO NOTHING`: no check-then-insert race (10 concurrent copies make 1 lead, tested). Source is not hashed: UI, CSV and webhook copies are one lead.<br>
**3. LLM reliability.** Gemini, then a swappable fallback (OpenRouter). Bad JSON: one retry with the validation error; timeout/429/5xx: one retry, then the next provider, within 20 s. All fail → `NEEDS_REVIEW` with Reprocess, never dropped.<br>
**4. Security.** Keys only in Vercel env; size/type checks; CSV formula cells neutralised; an SSRF guard (http(s), ports 80/443, public IPs, each redirect re-checked) on every outbound call.

**Edge cases.** Bad `raw_text` → 400 JSON error. Invented email/domain/budget → nulled, in `missing_fields`. Dead domain or 5 s timeout → logged, pipeline continues. Double Approve → one webhook, then 409. Webhook down → FAILED, Retry. Bad CSV row → isolated. Gibberish → REJECTED, no LLM call.

| Brief sample | Expected | Why |
| --- | --- | --- |
| Neha (FreightPulse), Aarav ($12k) | AUTO_QUALIFIED | SALES, business email with MX |
| Rohan, Acme Logistics ($8k) | live DNS decides | acmelogistics.io must verify |
| doc.rahul99@gmail.com | NEEDS_REVIEW | free email |
| BUY CHEAP FOLLOWERS | REJECTED | SPAM |
| billing bug, no email | NEEDS_REVIEW | SUPPORT |

**What differs.** A saved ✓/✗ routing checklist per lead, an impersonation guard, race safety tested on Postgres in CI, resumable batches, a 20-check live smoke test. Details: [docs/design-notes.md](docs/design-notes.md).

**Bugs I fixed** (full stories in the design notes)
- **Dead domains crashed production.** Smoke test: 500, not 201. The Vercel traceback ended in `socket.getaddrinfo` raising `OSError: [Errno 16] Device or resource busy`, but the SSRF guard only caught `gaierror`. I widened it to `OSError`: still fail-closed, and the lead is saved. Live test: 201.
- **CSV batches stalled.** SQLAlchemy `text()` read `:minute` inside `'llm:%:minute'` as a bind parameter, so the rate-limit capacity query failed. Unit tests mocked that query, so only production showed it; I bound the LIKE patterns as values.
- **Gmail impersonation.** "CEO of Stripe" from a Gmail address auto-qualified on stripe.com's live website. Now a website only proves the sender's own email domain; tests guard it.

**Two more weeks.** Batch worker queue, IP pinning against DNS rebinding, signed webhooks, a labelled set to tune 0.75.