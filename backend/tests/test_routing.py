import pytest

from app.services.routing import route


def lead(intent="SALES", confidence=0.9, email="neha@freightpulse.com", domain="freightpulse.com"):
    return {"intent": intent, "confidence_score": confidence, "email": email, "company_domain": domain}


def enrich(free=False, mx=True, live=False):
    return {"is_free_email": free, "domain_valid": mx, "website_live": live}


@pytest.mark.parametrize(
    "name, kwargs, expected",
    [
        ("junk text", dict(actionable=False, llm_failed=False, extracted=lead(), enrichment=enrich()), "REJECTED"),
        ("llm failed", dict(actionable=True, llm_failed=True, extracted=lead(), enrichment=enrich()), "NEEDS_REVIEW"),
        ("spam", dict(actionable=True, llm_failed=False, extracted=lead(intent="SPAM"), enrichment=enrich()), "REJECTED"),
        ("gibberish, no contact", dict(actionable=True, llm_failed=False,
            extracted=lead(intent="UNKNOWN", email=None, domain=None), enrichment=enrich()), "REJECTED"),
        ("billing bug, no email", dict(actionable=True, llm_failed=False,
            extracted=lead(intent="SUPPORT", email=None, domain=None), enrichment=enrich()), "NEEDS_REVIEW"),
        ("FreightPulse: business email, MX ok", dict(actionable=True, llm_failed=False,
            extracted=lead(), enrichment=enrich()), "AUTO_QUALIFIED"),
        ("clinic: gmail, no website", dict(actionable=True, llm_failed=False,
            extracted=lead(email="doc.rahul99@gmail.com", domain=None), enrichment=enrich(free=True)), "NEEDS_REVIEW"),
        ("low confidence", dict(actionable=True, llm_failed=False,
            extracted=lead(confidence=0.6), enrichment=enrich()), "NEEDS_REVIEW"),
        ("no MX but live website", dict(actionable=True, llm_failed=False,
            extracted=lead(), enrichment=enrich(mx=False, live=True)), "AUTO_QUALIFIED"),
        ("dead domain", dict(actionable=True, llm_failed=False,
            extracted=lead(), enrichment=enrich(mx=False, live=False)), "NEEDS_REVIEW"),
        ("sales but no email", dict(actionable=True, llm_failed=False,
            extracted=lead(email=None), enrichment=enrich(live=True)), "NEEDS_REVIEW"),
    ],
)
def test_routing_rules(name, kwargs, expected):
    status, reason = route(**kwargs)
    assert status == expected, f"{name}: {reason}"
    assert reason.startswith("Rule ")


def test_threshold_is_inclusive():
    status, _ = route(actionable=True, llm_failed=False, extracted=lead(confidence=0.75), enrichment=enrich())
    assert status == "AUTO_QUALIFIED"