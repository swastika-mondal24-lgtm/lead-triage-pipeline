from datetime import datetime, timezone

from app.core.context import request_id_var


def trace_event(stage: str, **details) -> dict:
    """One audit-trail entry. Stored in leads.trace and shown in the lead drawer."""
    event = {"at": datetime.now(timezone.utc).isoformat(), "stage": stage, **details}
    request_id = request_id_var.get()
    if request_id:
        event["request_id"] = request_id
    return event