"""Day 1 placeholder. Day 2 replaces extract() with Gemini and Groq plus validation."""
from app.core.trace import trace_event

NULLABLE_FIELDS = ["contact_name", "email", "company_name", "company_domain", "budget"]


def empty_extraction() -> dict:
    return {
        "contact_name": None, "email": None, "company_name": None, "company_domain": None,
        "intent": "UNKNOWN", "urgency": "LOW", "budget": None, "summary": "",
        "confidence_score": 0.0, "missing_fields": list(NULLABLE_FIELDS),
    }


def extract(raw_text: str) -> tuple[dict, bool, list[dict]]:
    """Return (extracted fields, llm_failed, trace events)."""
    return empty_extraction(), True, [trace_event("extract", ok=False, note="extractor not connected yet")]