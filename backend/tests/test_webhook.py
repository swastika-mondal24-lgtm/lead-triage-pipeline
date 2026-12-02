from app.services.webhook import build_payload


def test_payload_works_for_slack_discord_and_plain_receivers():
    lead = {"id": "abc", "status": "AUTO_QUALIFIED", "source": "email", "created_at": "2026-12-02",
            "routing_reason": "Rule 3", "enrichment": {},
            "extracted": {"contact_name": "Neha", "company_name": "FreightPulse", "intent": "SALES",
                          "urgency": "HIGH", "summary": "Wants automation"}}
    payload = build_payload(lead, "lead.auto_qualified")
    assert payload["lead_id"] == "abc" and payload["event"] == "lead.auto_qualified"
    assert payload["text"] == payload["content"]
    assert "Neha (FreightPulse)" in payload["text"] and len(payload["content"]) <= 2000