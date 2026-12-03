"""Deterministic triage. The LLM never sets the status: these rules do, in this order."""
CONFIDENCE_THRESHOLD = 0.75
QUALIFYING_INTENTS = {"SALES", "PARTNERSHIP"}


def _sender_proof(extracted: dict, enrichment: dict) -> str | None:
    """What proves the sender is a real business, or None.

    A free-mail address (gmail, outlook...) is never proof: anyone can claim to work anywhere.
    A live website only counts when it is the sender's own domain (the email's domain), so a
    gmail user who names a famous company cannot borrow that company's website as proof.
    """
    email = extracted.get("email")
    if not email or enrichment.get("is_free_email"):
        return None
    if enrichment.get("domain_valid"):
        return "business email with valid MX"
    email_domain = email.split("@", 1)[1]
    company_domain = extracted.get("company_domain")
    if enrichment.get("website_live") and company_domain in (None, email_domain):
        return "the sender's own live website"
    return None


def route(*, actionable: bool, llm_failed: bool, extracted: dict, enrichment: dict) -> tuple[str, str]:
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
    if enrichment.get("is_free_email"):
        return "NEEDS_REVIEW", "Rule 4: free email provider, so a person must confirm the sender's company."

    proof = _sender_proof(extracted, enrichment)
    if proof is None:
        return "NEEDS_REVIEW", "Rule 4: sender not verified (no MX record and no live website on the email's domain)."
    return "AUTO_QUALIFIED", f"Rule 3: {intent} with confidence {confidence:.2f}, verified by {proof}."

def explain(*, actionable: bool, llm_failed: bool, extracted: dict, enrichment: dict) -> list[dict]:
    """The same decision as a checklist of the auto-qualify gates: [{"check", "passed", "detail"}].

    Saved in the "route" trace event and shown in the lead drawer. All passed <=> AUTO_QUALIFIED
    (a test checks this for every routing case). It reuses _sender_proof, so it cannot drift from route().
    """
    if not actionable:
        return [{"check": "Text contains a real request", "passed": False, "detail": "fewer than 10 letters"}]
    if llm_failed:
        return [{"check": "AI extraction succeeded", "passed": False, "detail": "every provider failed, see trace"}]

    intent = extracted.get("intent") or "UNKNOWN"
    confidence = extracted.get("confidence_score") or 0.0
    email = extracted.get("email")
    proof = _sender_proof(extracted, enrichment)
    if enrichment.get("is_free_email"):
        proof_detail = "free email provider"
    elif proof:
        proof_detail = proof
    elif email:
        proof_detail = "no MX record and no live website on the email's domain"
    else:
        proof_detail = "no email to verify"
    return [
        {"check": "Intent is SALES or PARTNERSHIP", "passed": intent in QUALIFYING_INTENTS, "detail": intent},
        {"check": f"Confidence at least {CONFIDENCE_THRESHOLD}", "passed": confidence >= CONFIDENCE_THRESHOLD,
         "detail": f"{confidence:.2f}"},
        {"check": "Contact email present", "passed": bool(email), "detail": email or "missing"},
        {"check": "Sender verified (business email or own website)", "passed": proof is not None,
         "detail": proof_detail},
    ]