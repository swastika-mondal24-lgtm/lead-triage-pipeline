"""Deterministic triage: same inputs always give the same status. The LLM never sets status."""
CONFIDENCE_THRESHOLD = 0.75
QUALIFYING_INTENTS = {"SALES", "PARTNERSHIP"}


def route(*, actionable: bool, llm_failed: bool, extracted: dict, enrichment: dict) -> tuple[str, str]:
    """Return (status, human-readable reason naming the rule that decided)."""
    if not actionable:
        return "REJECTED", "Rule 0: no actionable text (fewer than 10 letters)."
    if llm_failed:
        return "NEEDS_REVIEW", "Rule 1: field extraction failed, so a person must read it."

    intent = extracted.get("intent") or "UNKNOWN"
    email = extracted.get("email")
    has_contact = bool(email or extracted.get("company_domain"))

    if intent == "SPAM":
        return "REJECTED", "Rule 2: classified as spam."
    if intent == "UNKNOWN" and not has_contact:
        return "REJECTED", "Rule 2: no business request and no contact details."
    if intent not in QUALIFYING_INTENTS:
        return "NEEDS_REVIEW", f"Rule 4: intent is {intent}; only SALES and PARTNERSHIP can auto-qualify."

    confidence = extracted.get("confidence_score") or 0.0
    if confidence < CONFIDENCE_THRESHOLD:
        return "NEEDS_REVIEW", f"Rule 4: confidence {confidence:.2f} is below {CONFIDENCE_THRESHOLD}."
    if not email:
        return "NEEDS_REVIEW", "Rule 4: no email address to contact."

    business_email_verified = not enrichment.get("is_free_email") and bool(enrichment.get("domain_valid"))
    website_verified = bool(enrichment.get("website_live"))
    if not (business_email_verified or website_verified):
        if enrichment.get("is_free_email"):
            return "NEEDS_REVIEW", "Rule 4: free email provider and no live company website."
        return "NEEDS_REVIEW", "Rule 4: domain not verified (no valid MX record and no live website)."

    proof = "business email with valid MX" if business_email_verified else "live company website"
    return "AUTO_QUALIFIED", f"Rule 3: {intent} with confidence {confidence:.2f}, verified by {proof}."