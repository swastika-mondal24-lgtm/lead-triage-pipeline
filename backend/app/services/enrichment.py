"""Day 1 placeholder. Day 2 adds live DNS and website checks."""
from app.core.trace import trace_event


def empty_enrichment(reason: str) -> dict:
    return {
        "domain_valid": False, "is_free_email": False, "website_live": False,
        "website_status_code": None, "website_title": None, "enrichment_errors": [reason],
    }


def enrich(extracted: dict) -> tuple[dict, list[dict]]:
    note = "enrichment not connected yet"
    return empty_enrichment(note), [trace_event("enrich", ok=False, note=note)]