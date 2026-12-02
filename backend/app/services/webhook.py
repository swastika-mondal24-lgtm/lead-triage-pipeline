"""Outbound webhook: POST the lead JSON when a lead is AUTO_QUALIFIED or APPROVED.

One attempt per trigger, 5-second timeout, SSRF-checked URL, every attempt logged on the lead.
A delivery failure never changes the lead's status; the reviewer can press Retry.
"""
import json
import logging

import httpx

from app.core.trace import trace_event
from app.services import leads_repo
from app.services.ssrf import UnsafeURL, check_url, safe_request

logger = logging.getLogger(__name__)
WEBHOOK_TIMEOUT = 5.0
SETTING_KEY = "webhook_url"


def summary_line(lead: dict) -> str:
    ex = lead.get("extracted") or {}
    who = ex.get("contact_name") or ex.get("email") or "Unknown sender"
    company = ex.get("company_name") or ex.get("company_domain") or "unknown company"
    return (f"[{lead['status']}] {who} ({company}), intent {ex.get('intent', 'UNKNOWN')}, "
            f"urgency {ex.get('urgency', 'LOW')}: {ex.get('summary', '')}")[:1900]


def build_payload(lead: dict, event_name: str) -> dict:
    line = summary_line(lead)
    return {
        "event": event_name,
        "lead_id": str(lead["id"]),
        "status": lead["status"],
        "source": lead["source"],
        "created_at": str(lead["created_at"]),
        "extracted": lead.get("extracted"),
        "enrichment": lead.get("enrichment"),
        "routing_reason": lead.get("routing_reason"),
        "text": line,      # Slack incoming webhooks require "text"
        "content": line,   # Discord webhooks require "content" (max 2000 characters)
    }


def post_json(url: str, payload: dict, idempotency_key: str) -> tuple[bool, int | None, str]:
    """(delivered, HTTP status or None, short response or error). Never raises."""
    try:
        check_url(url)
        response, body, _ = safe_request(
            "POST", url, total_timeout=WEBHOOK_TIMEOUT, max_redirects=0, max_bytes=2_000,
            content=json.dumps(payload, default=str).encode(),
            headers={"Content-Type": "application/json", "Idempotency-Key": idempotency_key})
        snippet = body.decode("utf-8", errors="replace")[:500]
        return 200 <= response.status_code < 300, response.status_code, snippet
    except UnsafeURL as exc:
        return False, None, f"blocked: {exc}"
    except httpx.TimeoutException:
        return False, None, f"timed out after {WEBHOOK_TIMEOUT:.0f}s"
    except httpx.HTTPError as exc:
        return False, None, f"request failed: {type(exc).__name__}"


def deliver(lead_id: str, event_name: str) -> dict:
    """Send the lead to the configured URL and record the outcome on the lead."""
    lead = leads_repo.get_lead(lead_id)
    if lead is None:
        return {"webhook_status": "FAILED", "detail": "lead not found"}
    url = leads_repo.get_setting(SETTING_KEY)
    if not url:
        event = trace_event("webhook", ok=False, trigger=event_name, note="no webhook URL configured")
        leads_repo.save_webhook_result(lead_id, webhook_status="SKIPPED", attempted=False, code=None,
                                       response=None, event=event)
        return {"webhook_status": "SKIPPED", "detail": "no webhook URL configured"}

    delivered, code, detail = post_json(url, build_payload(lead, event_name), f"{lead_id}:{event_name}")
    status = "DELIVERED" if delivered else "FAILED"
    event = trace_event("webhook", ok=delivered, trigger=event_name, http_status=code, detail=detail[:200])
    leads_repo.save_webhook_result(lead_id, webhook_status=status, attempted=True, code=code,
                                   response=detail, event=event)
    if not delivered:
        logger.warning("webhook failed lead=%s code=%s detail=%s", lead_id, code, detail[:120])
    return {"webhook_status": status, "http_status": code, "detail": detail}