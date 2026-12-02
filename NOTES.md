# Build notes

## Day 1
- created the basic environment
### AI Provider Feasibility Spike — Day 2

Date: 2 December 2026

#### Gemini — Primary LLM

- API authentication: Successful.
- Model discovery: Successful.
- Available candidate models:
  - gemini-2.5-flash-lite
  - gemini-3.1-flash-lite
  - gemini-flash-lite-latest
  - gemini-3.5-flash-lite
- Requests per minute (RPM): Pending verification.
- Requests per day (RPD): Pending verification.
- Actual inference test: Pending.

#### OpenRouter — Fallback LLM

- API authentication: Successful.
- Chat completion test: Successful.
- Requested model: openrouter/free
- Selected model:
  nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free
- Provider: NVIDIA
- Expected response: "ok"
- Actual response: "ok"
- Prompt tokens: 19
- Completion tokens: 25
- Total tokens: 44
- Inference cost: $0.00
- Free tier: Active.
- Requests per minute: 20 (documented limit).
- Requests per day: 50.
- Remaining daily requests at check: 50.
- Configured key spending limit: $100.
- Recorded spending: $0.

#### Design Decision

- Use Gemini as the primary extraction provider.
- Use OpenRouter as a fallback when Gemini fails
  due to provider errors or rate limits.
- Handle HTTP 429 responses gracefully.
- Route leads to NEEDS_REVIEW if both providers fail.


### Observed Gemini Rate Limits

| Model | RPM | TPM | RPD |
|---|---:|---:|---:|
| Gemini 3.5 Flash-Lite | 15 | 250,000 | 500 |
| Gemini 3.1 Flash-Lite | 15 | 250,000 | 500 |
| Gemini 2.5 Flash-Lite | 10 | 250,000 | 20 |
| Gemini 3.8 Flash | 5 | 250,000 | 20 |
| Gemini 3.6 Flash | 5 | 250,000 | 20 |
| Gemini 3 Flash | 5 | 250,000 | 20 |
| Gemini 2.5 Flash | 5 | 250,000 | 20 |
| Gemini 4 Hydrogen | 5 | 250,000 | 20 |
| Gemma 4 26B | 30 | 16,000 | 14,400 |
| Gemma 4 31B | 30 | 16,000 | 14,400 |

RPM = Requests per minute  
TPM = Tokens per minute  
RPD = Requests per day

These limits reflect the project's free-tier allocation at the time of testing and may change.


### Proposed Model Selection

**Primary candidate:** `gemini-3.5-flash-lite`

**Secondary candidate:** `gemini-3.1-flash-lite`

**External fallback:** `openrouter/free`

The Flash-Lite models provide a favourable balance of inference capacity and anticipated computational efficiency for structured information extraction, intent classification and confidence estimation.

Both shortlisted Gemini Flash-Lite models offer 500 daily requests, representing a 25-fold improvement over the 20 daily requests available for Gemini 2.5 Flash-Lite and several regular Flash models.

Gemma models provide substantially higher daily request allowances and may be evaluated as additional alternatives. However, their lower token throughput and structured extraction reliability must be assessed before integration.

Final model selection will depend on empirical evaluation of:

- Field-level extraction accuracy.
- Intent classification accuracy.
- Structured JSON compliance.
- Confidence score reliability.
- Inference latency.
- Rate-limit resilience.

###  Proposed Reliability Architecture

- Use Gemini Flash-Lite for primary structured extraction.
- Evaluate a secondary Gemini model for model-specific failures.
- Use OpenRouter as an external fallback provider.
- Handle rate-limit errors through bounded retries and exponential backoff.
- Perform deduplication before inference to conserve API quota.
- Validate LLM-generated outputs against a predefined schema.
- Keep final routing decisions deterministic and independent of direct LLM control.
- Route unresolved extraction failures to `NEEDS_REVIEW`.
