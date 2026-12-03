import pytest

from app.services.routing import explain, route


def lead(intent="SALES", confidence=0.9, email="neha@freightpulse.com", domain="freightpulse.com"):
    return {"intent": intent, "confidence_score": confidence, "email": email, "company_domain": domain}


def enrich(free=False, mx=True, live=False):
    return {"is_free_email": free, "domain_valid": mx, "website_live": live}


CASES = [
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
]


@pytest.mark.parametrize("name, kwargs, expected", CASES)
def test_routing_rules(name, kwargs, expected):
    status, reason = route(**kwargs)
    assert status == expected, f"{name}: {reason}"
    assert reason.startswith("Rule ")


def test_threshold_is_inclusive():
    status, _ = route(actionable=True, llm_failed=False, extracted=lead(confidence=0.75), enrichment=enrich())
    assert status == "AUTO_QUALIFIED"


# Day 4: a website only proves the sender when it is the sender's own domain.
def test_gmail_naming_a_real_company_is_not_auto_qualified():
    status, reason = route(actionable=True, llm_failed=False,
                           extracted=lead(email="ceo.stripe@gmail.com", domain="stripe.com"),
                           enrichment=enrich(free=True, mx=True, live=True))
    assert status == "NEEDS_REVIEW"
    assert "free email" in reason


def test_someone_elses_live_website_is_not_proof():
    status, _ = route(actionable=True, llm_failed=False,
                      extracted=lead(email="sales@dead-domain-xyz.io", domain="stripe.com"),
                      enrichment=enrich(mx=False, live=True))
    assert status == "NEEDS_REVIEW"


def test_own_live_website_still_counts_when_mx_is_missing():
    status, reason = route(actionable=True, llm_failed=False,
                           extracted=lead(email="neha@freightpulse.com", domain=None),
                           enrichment=enrich(mx=False, live=True))
    assert status == "AUTO_QUALIFIED"
    assert "own live website" in reason


@pytest.mark.parametrize("name, kwargs, expected", CASES)
def test_checklist_agrees_with_route(name, kwargs, expected):
    checks = explain(**kwargs)
    all_passed = all(c["passed"] for c in checks)
    assert all_passed == (expected == "AUTO_QUALIFIED"), f"{name}: {checks}"
    assert all({"check", "passed", "detail"} <= c.keys() for c in checks)