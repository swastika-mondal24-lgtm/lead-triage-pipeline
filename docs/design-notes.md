# Design notes

The long version of [DECISIONS.md](../DECISIONS.md).

## The most important decision

**The LLM only fills in fields; code decides everything.** Dedupe, live verification, status, webhook and review are deterministic, tested Python. A prompt injection can at worst produce wrong fields, and those still have to pass code checks (values must appear in the text) and live DNS/HTTP checks before anything is auto-qualified.

## Architecture

One Vercel project: React at `/`, FastAPI at `/api/*`, Neon Postgres. Form, CSV row and webhook all call one `process_lead`: validate → dedupe → extract → enrich → route → save → webhook. Each lead keeps an append-only trace, including the routing checklist that was applied.

## The four open decisions

- **CSV concurrency and rate limits.** Serverless has no worker, so the upload stores every row first (`QUEUED`, or `INVALID` with a reason) and the browser calls `/process` until done. Each call claims ≤3 rows with `FOR UPDATE SKIP LOCKED` and runs 2 at a time; stale claims are retaken after 2 min. LLM calls are counted per provider per minute/day in Postgres (instances share no memory); when full, `/process` answers "waiting" and the UI pauses. Rows end `DONE`, `INVALID` or `FAILED` (retry button, errors CSV).
- **Deduplication.** SHA-256 of lower-cased, whitespace-collapsed text, `UNIQUE` index, `INSERT … ON CONFLICT DO NOTHING`. No check-then-insert race: 10 identical concurrent requests make one lead (tested). Source is not hashed, so UI, CSV and webhook copies are one lead; repeats return the original (200) and add a trace event.
- **LLM reliability.** Gemini, then a swappable OpenAI-compatible fallback (`FALLBACK_PROVIDER`, OpenRouter by default). Invalid JSON or missing keys: one retry with the Pydantic error. Timeout/429/5xx: wait ≤3 s, retry once, then next provider; 20 s budget. All fail: lead saved as `NEEDS_REVIEW` with `llm_failed` and a Reprocess button, never dropped.
- **Security.** Keys only in Vercel env vars; the browser never calls an LLM. Size/type checks on every body; CSV export neutralises `= + - @`. One SSRF guard for the website check and webhook: http(s), ports 80/443, no credentials, every resolved IP public, every redirect hop re-checked. API responses are `no-store`, `nosniff`.

## Edge cases

| Input | Handling |
| --- | --- |
| `raw_text` missing / empty / not a string / bad JSON | 400 `{"error":{code,message,field}}`; over 50k chars 413 |
| Gibberish (<10 letters) or SPAM intent | REJECTED by rule, no LLM call for gibberish |
| Value not in the text (invented email, domain, budget) | nulled by code, listed in `missing_fields` |
| Dead domain, DNS timeout, website >5 s, bot-wall 403 | logged in `enrichment_errors`, pipeline continues, not counted as proof |
| Gmail naming a real company with a live site | NEEDS_REVIEW: a site only proves the sender's **own** email domain |
| Double-click Approve, two reviewers | conditional `UPDATE … WHERE status='NEEDS_REVIEW'`: one wins, other 409, one webhook |
| Webhook down | lead unchanged, FAILED logged with code, Retry button, `Idempotency-Key` header |
| Malformed CSV row, Excel BOM, wrong header | row isolated with reason; BOM stripped; bad header 400 |

## The brief's samples

Expected results: the fields come from the LLM and the verification from live DNS, so a real run can differ.

| Sample | Expected result and rule |
| --- | --- |
| Rohan, Acme Logistics, $8k, ASAP | SALES, urgency HIGH, budget "$8k"; AUTO_QUALIFIED only if acmelogistics.io has MX/A or a live site, else NEEDS_REVIEW |
| Neha, FreightPulse, "this week" | SALES, HIGH; business email with MX → AUTO_QUALIFIED; budget null and in `missing_fields` |
| doc.rahul99@gmail.com, clinic | SALES; free email → NEEDS_REVIEW; company and domain null, not guessed |
| Aarav, Northstar (northstar.ai), $12k | SALES, budget "$12k"; verified domain → AUTO_QUALIFIED |
| BUY CHEAP FOLLOWERS | SPAM → REJECTED |
| Billing bug, no email | SUPPORT → NEEDS_REVIEW (only SALES/PARTNERSHIP can auto-qualify) |

## How this app differs

A ✓/✗ routing checklist saved with every lead; the impersonation guard above; race safety proved by integration tests on real Postgres in CI (dedupe, approve, batch claims, rate counter); resumable batches that survive a refresh; a swappable second LLM; a per-hop SSRF guard; a live smoke script (`examples/smoke.sh`, 20 checks) run against the deployed app.

## Debugging stories

How each problem was found, what caused it, how it was fixed and how the fix was checked.

### 1. Dead-domain leads crashed production

- **Symptom:** in the live smoke test, the dead-domain check expected HTTP 201 and got 500. A normal lead (Microsoft) still returned 201, and the Vercel logs showed Gemini answering 200, so the AI step was fine.
- **Investigation:** I compared single curl requests, then followed the Vercel traceback: `ingest.py` → `pipeline.py` → `enrichment.py` → `ssrf.py` → `socket.getaddrinfo()`, which raised `OSError: [Errno 16] Device or resource busy`.
- **Root cause:** the SSRF guard caught only `socket.gaierror` and `UnicodeError`. On Vercel, a failed lookup can raise a plain `OSError`, which escaped through the enrichment worker and crashed the request.
- **Fix:** catch `OSError` (which `gaierror` is a subclass of) and treat it as "host does not resolve". The guard still fails closed: no request is made to a host it could not check. Commit `fix(ssrf): handle OS-level DNS resolution errors`.
- **Verification:** the live smoke test returned 201 for the dead domain afterwards.
- **Lesson:** a failed external check must never crash ingestion. Fix the exception boundary; do not weaken the security check.

### 2. The rate-limit query needed two fixes

- **Symptom:** CSV batch processing stalled at the rate-limit capacity check.
- **Root cause:** the query used `LIKE 'llm:%:minute'` inside SQLAlchemy `text()`. `text()` reads `:minute` (and `:day`) as bind parameters even inside a quoted string, so the query failed with "A value is required for bind parameter 'minute'". The unit tests replaced this function with a fake, so only the real database showed the problem.
- **Fix:** pass the patterns as bound values (`:minute_pattern`, `:day_pattern`). Commit `fix(rate-limit): correct SQLAlchemy bind parameters in usage query`. A second commit, `fix(rate-limit): correct SQLAlchemy bucket query`, fixed a further problem in the same query: _one sentence on what that diff changed (run `git show` on that commit)_.
- **Verification:** after both fixes were deployed, live CSV batches ran to completion.
- **Lesson:**  Rate limiting is part of correctness, so I fixed the query instead of switching the limit off.

### 3. A Gmail sender could impersonate a real company

- **Problem:** "Hi, I'm the CEO of Stripe (stripe.com) ... stripe.ceo@gmail.com" could be AUTO_QUALIFIED: the AI said SALES with high confidence, and stripe.com's website is live.
- **Root cause:** the rule treated "the company's website is live" as proof that the sender belongs to that company. A website proves the company exists, not who is writing.
- **Fix:** a free-email address never auto-qualifies, and a website only counts as proof when it is on the sender's own email domain. A real company whose MX lookup fails but whose own website is live still qualifies. Three routing tests were added. Commit `fix(routing): free email never auto-qualifies; a website only proves the sender's own domain`.
- **Verification:** live, the Stripe/Gmail request returned 201 with NEEDS_REVIEW and "Rule 4: free email provider, so a person must confirm the sender's company", even though the AI reported SALES at 0.95 and the website was live.
- **Limit:** DNS and HTTP checks still cannot prove that a person controls a particular mailbox.

### 4. Smoke tests failed while the API worked

- **Symptom:** the expanded smoke suite reported 17 passed, 3 failed: a new lead got 400 instead of 201, the repeated lead 400 instead of 200, and the Gmail case returned an empty status.
- **Investigation:** before touching the backend, I sent the same requests one at a time with curl. The new lead returned 201, the repeat returned 200 with `duplicate: true`, and the Gmail case returned 201 with NEEDS_REVIEW. So the API was right and the test script was wrong.
- **Fix:** corrected how `examples/smoke.sh` builds the JSON payloads (the `UNIQUE` and `GMAIL` texts) and reads the status from the response.
- **Lesson:**  Reproducing each step separately showed which side was at fault.

### 5. The deployment URL put a login in front of the API

- **Symptom:** the first production smoke run gave 0 passed, 17 failed, mostly HTTP 302 and 401, although the health check had worked earlier.
- **Root cause:** the script was pointed at the long, deployment-specific Vercel URL. Vercel protects those URLs with a login by default.
- **Fix:** use the stable production domain, `https://lead-triage-pipeline.vercel.app`. The same run went from 0/17 to 14/17, and the rest were fixed separately (stories 1 and 4).
- **Why it matters:** it separated a hosting setting from application bugs

### 6. Prompt injection against automatic qualification

This is a design decision tested with hostile input, not a bug found in production.

- **Risk:** lead text can tell the LLM to answer SALES, confidence 1.0 and AUTO_QUALIFIED.
- **Design:** the LLM only extracts fields. Schema validation, the "value must appear in the text" checks, live DNS/HTTP checks, routing and the webhook are all application code.
- **Evidence:** one injection attempt was REJECTED as SPAM (confidence 0.95, sender-domain check failed); another went to NEEDS_REVIEW. Neither was auto-qualified.
- **Limit:** these tests passed, but they do not prove immunity to every prompt injection. The defence is that the LLM's answer is never trusted to make the decision.

## Other safeguards

These are safeguards built in on purpose, not bugs found in production.

| Problem | Approach | Why it matters |
| --- | --- | --- |
| The same lead submitted twice | Normalised hash, unique index, `ON CONFLICT DO NOTHING` | No duplicate records and no wasted LLM calls |
| Two reviewers approve at once | Conditional status update, tested with concurrent requests | Only one approval and one webhook |
| Duplicate webhook deliveries | `Idempotency-Key` header and delivery state on each lead | The receiver can drop repeats |
| Browsers caching lead data | `Cache-Control: no-store` on every API response | Names and emails are not cached |
| Scripts in lead text (XSS) | React renders lead text as escaped text | Submitted scripts never run in the dashboard |
| Server-side request forgery | Scheme, port and public-IP checks on every hop | The server cannot be pointed at internal addresses |
| Interrupted CSV processing | Batch progress stored in Postgres | Reopening the page resumes the batch |
| DNS blocked on the host | dnspython with a DNS-over-HTTPS fallback | Lookups work across environments |
| "Why did this lead get this status?" | Per-gate checklist saved in the trace | Every decision can be audited |
| LLM quota running out | Postgres counters and a fallback provider | No surprise 429s; leads go to review, not lost |
| Malformed requests | Explicit validation with structured 400 errors | Bad input never enters the pipeline |
