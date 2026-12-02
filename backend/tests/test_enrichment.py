from app.services import enrichment
from app.services.enrichment import enrich, extract_title


def fake_checks(monkeypatch, dns_result=(True, None, {"mx": ["10 mx.example.com."]}),
                web_result=({"website_live": True, "website_status_code": 200, "website_title": "Hi"}, None)):
    calls = {"dns": [], "web": []}

    def dns(domain):
        calls["dns"].append(domain)
        return dns_result

    def web(domain):
        calls["web"].append(domain)
        return web_result

    monkeypatch.setattr(enrichment, "check_dns", dns)
    monkeypatch.setattr(enrichment, "check_website", web)
    return calls


def test_business_email_checks_its_domain_twice(monkeypatch):
    calls = fake_checks(monkeypatch)
    result, events = enrich({"email": "neha@freightpulse.com", "company_domain": "freightpulse.com"})
    assert calls == {"dns": ["freightpulse.com"], "web": ["freightpulse.com"]}
    assert result["domain_valid"] and result["website_live"] and not result["is_free_email"]
    assert result["enrichment_errors"] == []
    assert [e["stage"] for e in events] == ["enrich_dns", "enrich_website"]


def test_free_email_is_flagged_and_gmail_website_is_not_checked(monkeypatch):
    calls = fake_checks(monkeypatch)
    result, _ = enrich({"email": "doc.rahul99@gmail.com", "company_domain": None})
    assert result["is_free_email"] is True
    assert calls["web"] == []
    assert "website: no company domain to check" in result["enrichment_errors"]


def test_no_contact_details_records_errors_but_does_not_crash(monkeypatch):
    fake_checks(monkeypatch)
    result, events = enrich({"email": None, "company_domain": None})
    assert result["domain_valid"] is False and len(result["enrichment_errors"]) == 2
    assert events == []


def test_dead_domain_is_recorded(monkeypatch):
    fake_checks(monkeypatch, dns_result=(False, "dns: deadco.io does not exist", {}),
                web_result=({"website_live": False, "website_status_code": None, "website_title": None},
                            "website: https timed out after 5s"))
    result, _ = enrich({"email": "a@deadco.io", "company_domain": "deadco.io"})
    assert result["domain_valid"] is False and result["website_live"] is False
    assert len(result["enrichment_errors"]) == 2


def test_title_extraction():
    assert extract_title(b"<html><head><TITLE>\n Acme &amp; Co \n</TITLE>") == "Acme & Co"
    assert extract_title(b"<html>no title</html>") is None