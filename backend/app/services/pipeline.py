"""The one code path every channel (form, webhook, CSV row) goes through."""
import logging

from app.core.trace import trace_event
from app.services import leads_repo, webhook
from app.services.enrichment import empty_enrichment, enrich
from app.services.extractor import empty_extraction, extract
from app.services.intake import content_hash, is_actionable
from app.services.routing import explain, route

logger = logging.getLogger(__name__)


def to_response(lead_id, status, extracted, enrichment, routing_reason, duplicate=False) -> dict:
    return {
        "lead_id": lead_id, "status": status, "extracted": extracted,
        "enrichment": enrichment, "routing_reason": routing_reason, "duplicate": duplicate,
    }


def run_stages(lead_id: str, raw_text: str) -> tuple[str, dict, dict, str]:
    """Extract, enrich, route, save. Each stage records trace events; none can abort the lead."""
    events: list[dict] = []
    actionable = is_actionable(raw_text)
    if actionable:
        extracted, llm_failed, extract_events = extract(raw_text)
        events += extract_events
        if llm_failed:
            enrichment = empty_enrichment("skipped: extraction failed, nothing to verify")
        else:
            enrichment, enrich_events = enrich(extracted)
            events += enrich_events
    else:
        extracted, llm_failed = empty_extraction(), False
        enrichment = empty_enrichment("skipped: no actionable text")
        events.append(trace_event("prefilter", actionable=False))
        
    facts = dict(actionable=actionable, llm_failed=llm_failed, extracted=extracted, enrichment=enrichment)
    status, reason = route(**facts)
    events.append(trace_event("route", status=status, reason=reason, checks=explain(**facts)))
    leads_repo.save_result(lead_id, status=status, extracted=extracted, enrichment=enrichment,
                           routing_reason=reason, llm_failed=llm_failed, events=events)

    if status == "AUTO_QUALIFIED":
        try:
            webhook.deliver(lead_id, "lead.auto_qualified")
        except Exception:  # the lead is already saved; a webhook problem must not lose it
            logger.exception("webhook delivery crashed for lead %s", lead_id)
    return status, extracted, enrichment, reason


def process_lead(lead: dict, channel: str) -> tuple[dict, int]:
    """Run one validated lead through the pipeline. Return (response body, HTTP status)."""
    raw_hash = content_hash(lead["raw_text"])
    lead_id = leads_repo.insert_new(
        source=lead["source"], external_id=lead["external_id"], raw_text=lead["raw_text"],
        raw_hash=raw_hash, first_event=trace_event("received", channel=channel, source=lead["source"]),
    )

    if lead_id is None:  # exact duplicate: return the original, note the repeat in its trace
        existing = leads_repo.record_duplicate(raw_hash, trace_event("duplicate_seen", channel=channel))
        http_status = 202 if existing["status"] == "PROCESSING" else 200
        body = to_response(str(existing["id"]), existing["status"], existing["extracted"],
                           existing["enrichment"], existing["routing_reason"], duplicate=True)
        return body, http_status

    status, extracted, enrichment, reason = run_stages(lead_id, lead["raw_text"])
    return to_response(lead_id, status, extracted, enrichment, reason), 201