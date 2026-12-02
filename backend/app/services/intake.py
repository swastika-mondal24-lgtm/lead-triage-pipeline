"""Validation and normalisation of incoming leads."""
import hashlib
import json

from app.core.errors import ApiError

MAX_BODY_BYTES = 64_000
MAX_RAW_TEXT_CHARS = 50_000
MIN_LETTERS_FOR_ACTIONABLE = 10
ALLOWED_SOURCES = {"email", "form", "dm", "transcript"}


def normalize_source(value: object) -> str:
    """Be lenient: a messy or missing source should not lose a lead."""
    if isinstance(value, str) and value.strip().lower() in ALLOWED_SOURCES:
        return value.strip().lower()
    return "unknown"


def parse_ingest_body(body: bytes) -> dict:
    if len(body) > MAX_BODY_BYTES:
        raise ApiError(413, "payload_too_large", f"Request body must be under {MAX_BODY_BYTES} bytes.")
    try:
        data = json.loads(body)
    except ValueError:
        raise ApiError(400, "invalid_json", "Request body must be valid JSON.") from None
    if not isinstance(data, dict):
        raise ApiError(400, "invalid_json", "Request body must be a JSON object.")

    raw_text = data.get("raw_text")
    if raw_text is None:
        raise ApiError(400, "missing_field", "raw_text is required.", "raw_text")
    if not isinstance(raw_text, str):
        raise ApiError(400, "invalid_type", "raw_text must be a string.", "raw_text")
    raw_text = raw_text.replace("\x00", "").strip()  # Postgres text cannot store NUL bytes
    if not raw_text:
        raise ApiError(400, "empty_field", "raw_text must not be empty.", "raw_text")
    if len(raw_text) > MAX_RAW_TEXT_CHARS:
        raise ApiError(413, "raw_text_too_long", f"raw_text must be under {MAX_RAW_TEXT_CHARS} characters.", "raw_text")

    external_id = data.get("external_id")
    if external_id is not None and not isinstance(external_id, (str, int)):
        raise ApiError(400, "invalid_type", "external_id must be a string.", "external_id")

    return {
        "source": normalize_source(data.get("source")),
        "raw_text": raw_text,
        "external_id": str(external_id)[:200] if external_id is not None else None,
    }


def content_hash(raw_text: str) -> str:
    """Same words, any case or spacing, from any channel = same lead."""
    normalized = " ".join(raw_text.lower().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def is_actionable(raw_text: str) -> bool:
    """Cheap pre-filter before spending an LLM call: '!!!' or '123' is not a lead."""
    return sum(ch.isalpha() for ch in raw_text) >= MIN_LETTERS_FOR_ACTIONABLE